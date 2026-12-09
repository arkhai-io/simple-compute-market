# Physical Provisioning Specification

## Purpose

Define the implemented allocation-backed executor dispatch, asynchronous job, and lease release behavior in the compute provisioning service.

## Requirements

### Requirement: Service calls use the shared version 3 identity contract

A provisioning authority MUST authenticate each inbound service request with
the shared `arkhai.market-request-signature.v3` profile and MUST sign each response with
the shared response profile. Verification MUST use the complete counterparty
principal selected by route and authority state, bind the request or response
body digest, require the authority's own principal in the request's audience,
enforce bounded freshness, classify replay durably, and run locally without a
chain or external identity call. Only the version 3 request and response
profiles authenticate the service boundary; shared credentials, caller-selected
expected identities, and unsigned mutation responses MUST NOT do so.

The authority MUST durably reserve `(principal, request_id)` with the request's
hash before dispatch, and resolve an exact retry as the route's declared
exact-retry resolution says: a `RERUN` route runs again, and a `RECORDED` route
returns the recorded status and body under a freshly signed response without
repeating the operation. On a `RERUN` route one caller MAY reclaim an exact
unfinished request after its dispatch lease expires; a `RECORDED` request is
dispatched once, as `marketplace-identity` requires. An in-progress exact retry
or reuse with changed signed content MUST NOT dispatch a second operation.
Relay token rotation and grant-key staging MUST be declared `RECORDED`: each
replaces the relay's value with the request's, and its response holds no secret.

#### Scenario: An inbound request is authenticated

- **WHEN** a storefront calls a provisioning authority with a correctly signed
  version 3 request
- **THEN** the authority verifies its role, exact registered principal, method,
  semantic operation and resource, audience, request identity, origin,
  `created`, and body digest before dispatch

#### Scenario: Request content is changed

- **WHEN** any bound request field or body content is changed after signing
- **THEN** verification fails before the authority performs the operation

#### Scenario: A mutation response is returned

- **WHEN** the authority acknowledges a state-changing request
- **THEN** it signs the status, the request binding, authority principal,
  `created`, and body digest, and the caller verifies that exact authority
  before accepting the acknowledgement

#### Scenario: An exact completed request to a convergent route is retried

- **WHEN** a caller repeats an exact `terminate` request for a lease after losing
  the acknowledgement
- **THEN** the route runs again, finds the lease already releasing or released,
  and answers its current state under a fresh signed response

#### Scenario: An exact completed request is retried

- **WHEN** a caller repeats an exact `POST relays` request that named no relay
  ID, within the retention, after losing the acknowledgement
- **THEN** the authority returns the recorded outcome under a fresh signed
  response and creates no second relay

#### Scenario: An unfinished request is retried

- **WHEN** an exact retry arrives while the original dispatch lease remains
  active
- **THEN** the authority rejects it as still in progress without dispatching a
  second operation

#### Scenario: A grant-key staging is retried after a later staging

- **WHEN** an operator stages a relay grant key and loses the acknowledgement,
  stages another, and the first staging's exact retry arrives within the
  retention
- **THEN** the authority answers the first staging's recorded outcome, its
  public half, and the later staged key remains staged

#### Scenario: A request identity is replayed

- **WHEN** a previously reserved request identity is reused with changed
  content, operation, role, principal, or origin
- **THEN** the authority rejects it as a replay conflict rather than dispatching
  the operation

#### Scenario: Verification runs without external dependencies

- **WHEN** an Ed25519 or EIP-191 signature is verified
- **THEN** verification completes locally without a chain node, RPC endpoint,
  or external identity service

### Requirement: Provisioning role principals are exact and durably registered

The provisioning authority MUST resolve the active complete scheme-tagged
principal set for each required `seller` or `admin` role through its durable
principal-authority registry. Initial configuration MAY seed a role only when
the registry has no binding and MUST NOT overwrite persisted authority state.
The route-selected role and registry-selected principal set MUST determine
authorization; a body field, bare address, URL, provider identifier, or private
credential MUST NOT select or imply authority.

Provisioning clients MUST receive the endpoint and exact expected service
authority principal from registry or composition context independently of
request content. A cryptographically valid response from any other principal
MUST fail verification.

#### Scenario: A configured role seeds an empty registry

- **WHEN** the authority starts without a persisted binding for a supported
  caller role
- **THEN** it records that role's configured complete principal as the first
  authority generation

#### Scenario: Configuration differs from durable authority state

- **WHEN** a persisted role binding already exists and bootstrap configuration
  names another principal
- **THEN** the persisted registry remains authoritative

#### Scenario: A valid unregistered principal calls a route

- **WHEN** a cryptographically valid principal is absent from the active set
  for the route's required role
- **THEN** authorization fails before the handler or any external effect runs

#### Scenario: A different service principal signs a response

- **WHEN** a valid principal other than the client registry's expected
  provisioning authority signs the response
- **THEN** the client rejects the acknowledgement

### Requirement: Provisioning identity credentials and package boundaries are isolated

The provisioning service MUST construct its signer from private credential
material supplied through an approved secret boundary, require that signer to
match its configured public principal, and keep the service signer independent
from storefront and administrator trust principals and optional chain-wallet
credentials. Ordinary configuration, durable authority and replay records,
request and response bodies, logs, manifests, and diagnostics MUST contain only
public principals, trust pins, proofs, and operation metadata, never private
signing material.

Compute provisioning service and client packages MUST consume the shared
identity package's scheme-tagged principals, signer and verifier contracts,
canonical request and response models, replay primitives, and rotation models.
They MUST NOT derive addresses, inspect raw private keys, branch on signature
encoding, or define a second service-signature protocol.

#### Scenario: A wallet-free authority is configured

- **WHEN** the service and its counterparty use Ed25519 principals
- **THEN** authenticated provisioning requests, responses, replay recovery, and
  rotation run without an EVM wallet, RPC endpoint, chain ID, or EVM private key

#### Scenario: EIP-191 is explicitly configured

- **WHEN** a provisioning role uses an EIP-191 principal
- **THEN** the same canonical request and response coverage applies and proof
  verification remains local

#### Scenario: The service credential is loaded

- **WHEN** composition constructs the provisioning authority signer
- **THEN** it consumes the secret-injected credential, verifies that the
  resulting public principal matches configuration, and exposes only the
  signer operation and public principal to orchestration

#### Scenario: Provisioning package boundaries are inspected

- **WHEN** service and client identity dependencies are checked
- **THEN** protocol canonicalization, cryptographic scheme dispatch, replay
  classification, and rotation proof validation resolve from the shared
  identity package rather than provisioning-specific copies

### Requirement: Counterparty principals rotate with dual proof

A provisioning authority MUST rotate a durable role binding only when the
active and replacement principals both sign the same bounded rotation
statement for that stable role subject and authority. It MUST record the
replacement as a new generation, accept both principals only during the
recorded overlap, retire the old principal when the overlap closes, and retain
the rotation audit. Disablement MUST remain distinct from rotation and MUST
remove authority without assigning it to another principal.

#### Scenario: A counterparty rotates its principal

- **WHEN** valid old-principal and replacement-principal proofs authorize a
  bounded overlap
- **THEN** either principal authenticates the same counterparty role until the
  overlap expires or the old principal is explicitly retired

#### Scenario: Replacement proof is absent

- **WHEN** a rotation request names a replacement principal without its proof
  over the same rotation statement
- **THEN** the authority does not bind or promote that principal

#### Scenario: A retired principal is used

- **WHEN** a counterparty signs with a principal whose overlap has ended
- **THEN** the call is rejected

#### Scenario: A counterparty is disabled

- **WHEN** an operator disables a counterparty binding
- **THEN** no principal retains authority, the audit history remains, and the
  operation does not transfer that authority to another principal

### Requirement: Executor-dispatched lifecycle
Market-managed release MUST begin the reservation's fulfillment teardown through one provider-neutral release executor, whatever the reservation's offering mode; the fulfillment's provider dispatches the domain's teardown. Direct VM host administration endpoints MAY remain separate operator surfaces.

#### Scenario: Bare-metal allocation is released
- **WHEN** its lease lifecycle invokes release
- **THEN** release begins the bare-metal fulfillment's durable teardown, whose provider dispatches the bare-metal reclaim rather than VM teardown

### Requirement: Durable asynchronous jobs
Provisioning operations MUST expose durable job identity and terminal status while the in-process worker queue executes provider actions.

#### Scenario: Client polls an accepted job
- **WHEN** the worker completes or fails the action
- **THEN** the job status exposes a terminal result or error linked to the allocation/deal

### Requirement: Allocation-backed lease release
Lease expiry MUST invoke the configured executor release delegate before capacity is reported released; failed release MUST remain observable and operator-repairable.

#### Scenario: Teardown fails
- **WHEN** the release delegate returns a failure that no rerun of the teardown will retry
- **THEN** capacity remains unavailable, the lease enters `release_failed`, and retry/force-release controls remain available

### Requirement: Site-backed release lifecycle
Compute lease lifecycle MUST use an injected site-authority port and MUST NOT report capacity released until the selected executor release succeeds or an operator performs an explicit force-release action.

#### Scenario: Executor release succeeds
- **WHEN** a lease expires and its registered executor completes teardown or reclaim
- **THEN** compute lifecycle records successful allocation release through the site-authority port and capacity becomes available

#### Scenario: Executor release fails
- **WHEN** VM teardown or bare-metal reclaim returns a failure that no rerun of the teardown will retry
- **THEN** the allocation remains unavailable, the lease exposes `release_failed`, and retry and force-release controls retain the failure evidence

#### Scenario: Operator force-releases allocation
- **WHEN** an authorized operator force-releases after an unrecoverable executor failure
- **THEN** the audit state distinguishes the operator override from successful physical teardown

Release submission and release-completion reads are separate seams, and neither is selected by offering mode. Every offering mode's teardown is a durable, multi-step fulfillment aggregate (see the Fulfillment specification's "Fulfillment convergence worker") with its own dispatch and status-convergence passes, running independently of the lease watchdog's own poll cadence; what a provider does to tear down differs by mode, not how lease lifecycle begins it or observes completion. Compute lease lifecycle is therefore mode-agnostic: one provider-neutral release executor begins the aggregate's teardown and one status port reads the aggregate, so adding a mode registers a fulfillment provider and touches neither seam. The delegation shape — the narrow fulfillment-teardown port, the durable `fulfillment_id` as release tracking identifier, and the failure-propagation contract for unexpected submission errors — is the formal subject of "Lease release delegates to durable fulfillment teardown" and "Lease release and fulfillment teardown have separate retry ownership" below (`## Relationship to fulfillment`).

#### Scenario: VM lease release begins durable fulfillment teardown

- **WHEN** a VM lease is due for release, whether by watchdog-detected expiry or an explicit early-termination request
- **THEN** the executor delegate begins the fulfillment aggregate's teardown and returns its fulfillment identifier as the job the lease lifecycle polls, rather than submitting provider work directly

#### Scenario: Bare-metal lease release begins durable fulfillment teardown

- **WHEN** a bare-metal lease is due for release, whether by watchdog-detected expiry or an explicit early-termination request
- **THEN** the same provider-neutral delegate begins the bare-metal fulfillment's teardown and returns its fulfillment identifier, and no reclaim job is submitted outside the aggregate

#### Scenario: Executor release delegate has nothing to poll

- **WHEN** a lease is due for release but the release executor finds no fulfillment aggregate to tear down, so it reports no job to poll
- **THEN** capacity is released directly only if the reservation's provenance proves that nothing was dispatched; otherwise the lease enters `release_failed` and capacity stays held until an operator force-releases it, and nothing to poll never counts as a completed release by itself

### Requirement: Explicit early lease termination

An authorized caller MUST be able to end a lease before its natural expiry through the same release mechanism the watchdog's expiry sweep uses, rather than through a separate termination code path.

#### Scenario: Caller terminates a lease before its natural end

- **WHEN** an authorized caller requests termination of a lease whose end time has not yet passed
- **THEN** release begins immediately through the reservation's registered executor delegate, without waiting for a watchdog cycle and without bypassing the release-job tracking a watchdog-detected expiry would also go through

### Requirement: Lifecycle dependency isolation
Generic lease lifecycle and watchdog scheduling MUST depend on executor and site ports rather than concrete VM, bare-metal, storefront, or HTTP client implementations.

#### Scenario: Lifecycle is tested with registered delegates
- **WHEN** a test registers independent site and executor delegates
- **THEN** lease expiry, failure, retry, and release transitions execute without importing a concrete domain or storefront composition root

### Requirement: Adapter-owned compute execution
VM and bare-metal execution MUST consume the common compute-provisioning envelope. Domain adapter contributions MUST own action-specific validation, execution preparation, codec and playbook selection, domain result interpretation, credential meaning, and release behavior; reusable execution technology MAY own the mechanics of invoking a prepared execution.

#### Scenario: Generic provisioner dispatches VM work
- **WHEN** a committed allocation identifies the VM executor and a supported action
- **THEN** generic orchestration selects the registered VM adapter without importing or inspecting VM request fields

#### Scenario: Generic provisioner dispatches bare-metal work
- **WHEN** a committed allocation identifies the bare-metal executor and a supported action
- **THEN** generic orchestration selects the registered bare-metal adapter without importing or inspecting access-grant fields

#### Scenario: Shared Ansible mechanics run a domain's job
- **WHEN** a VM or bare-metal job runs through the shared Ansible executor
- **THEN** the domain's codec renders its variables and interprets its result, and the shared mechanics hold no VM or bare-metal meaning

### Requirement: Compute-owned caller contract
Shared storefront/provisioner DTOs, the job, host, credential, lease, system-status, worker-control, and mock-rule wire models, and the family's route contracts MUST be owned by compute provisioning rather than the VM domain, in a contracts distribution that depends on no service, persistence, or web-framework package. Routes the provisioning service hosts for another capability, such as resource-pool administration and capacity-definition import, MUST keep that capability's models, contracts, and client; hosting a route does not make it compute provisioning's. The family's typed client MUST be a separate client distribution depending on no service, persistence, or web-framework package: only that contracts distribution, the core carrier package, the identity kit, its HTTP library, and its model library; it offers async and sync variants with identical operations, and the family kit itself MUST contain no client. The family's mock mechanism is the family's capability wherever it is mounted: the contracts distribution MUST own its route contracts as one template instantiated by a mount, a path prefix and an operation-name prefix, and the family client MUST offer its typed client over a mount; a compute domain MUST contribute only its mount for those routes, never declarations of its own. Each compute domain's client package MAY offer an extension over the family client's authenticated transport for other routes that domain mounts; direct VM operator APIs MAY retain VM-owned VM action, relay, and VM pool-configuration models; callers import compute-owned models from the contracts distribution. Compute provisioning MUST NOT name a domain's routes: a domain, an execution implementation, or another capability MUST contribute the route contracts of the routes it mounts, and for the mock mechanism's routes a domain contributes them through its mount. The service's request authentication MUST resolve requests against the table the provisioning service's composition root assembles from those contributions; each typed client MUST sign its routes from its owner's contracts. Where the owner's contracts are one declaration that both the service's table and the client read, as the compute family's, the resource-pool authority's, the Ansible implementation's, and each domain's are, operation, resource binding, and roles cannot diverge. Where an owner keeps separate server and client declarations, as the site capacity authority does, a contract-parity test MUST hold the two equal in method, path, operation, resource binding, and the models they exchange.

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
- **THEN** it contributes their route contracts, and neither the compute-provisioning client nor the service's authentication needs a compute-provisioning change to sign or authorize them

#### Scenario: An operator reads a lease
- **WHEN** an operator reads a VM or bare-metal lease through the generic lease routes
- **THEN** the response is the neutral lease view, carrying no VM-only field

#### Scenario: A test reads a mock rule through the family client
- **WHEN** a test lists or installs a bare-metal or VM mock rule through the family's mock-rule client, constructed with that domain's mount
- **THEN** the request is signed with the domain's existing path and operation name, and the test receives the family's typed rule model from the contracts distribution

#### Scenario: A compute domain mounts the mock mechanism
- **WHEN** a compute domain mounts the mock mechanism's routes
- **THEN** it states its path prefix and operation-name prefix, and its route contracts and typed client come from the family without a declaration of its own

#### Scenario: An operator runs a worker control
- **WHEN** an operator checks leases, runs or advances a convergence cycle, or rotates the provisioning identity through the family client
- **THEN** the answer is a typed model from the contracts distribution

### Requirement: Compute-owned provisioning service

Cross-domain compute orchestration, including mechanism-neutral fulfillment coordination, MUST run from a deployable service owned by `provisioning/compute`, while VM and bare-metal packages retain their concrete executor and fulfillment-provider semantics and register them through explicit adapter bundles.

#### Scenario: Compute service starts with configured adapters

- **WHEN** the compute provisioner starts with VM and bare-metal adapters configured
- **THEN** it mounts generic job, lease, capacity, fulfillment, health, and watchdog surfaces plus each adapter's declared executor, provider, and operator surfaces

#### Scenario: Generic service is inspected for dependencies

- **WHEN** package and import boundaries are checked
- **THEN** generic compute service modules do not import concrete VM or bare-metal request, action, result, playbook, provider, fulfillment-requirement, or access models

### Requirement: Validated executor registration

Service composition MUST reject duplicate job-executor registrations for one `(offering_mode, action)` key, duplicate fulfillment-provider identities, and incomplete adapter bundles before accepting traffic. A job executor MUST be selected by the `offering_mode` it serves together with its action; no surface may name that selector `executor_kind`, `offering_type`, or `virtualization_type`. Executor and provider registries MUST remain separate authority dimensions: registering or resolving a provider does not claim, infer, or override an executor's offering mode. A fulfillment provider submits its jobs to the job authority, which resolves each job's executor through the executor table.

`executor` names the job-execution abstraction and nothing else when it is the head noun. It MUST NOT stand in for the offering mode, the machine, or the delivery handler: the mode is an offering mode, the machine is a host, and the handler is a provider. The abstraction keeps the name because it executes a job and returns its outcome; only its selector moves.

`executor_`-prefixed compounds naming the abstraction's own targets, references, or actions MUST retain the name, because `executor` carries its execution sense in them rather than standing in for another concept. `executor_ref` is the executor's reference, `executor_target` is the target of an executor action, and an executor action envelope carries an executor action; none of these is the mode, the machine, or the handler as a head noun. This requirement's prohibition therefore applies to the head noun and MUST NOT be read as a prohibition on the prefix.

#### Scenario: An executor-prefixed compound names the abstraction's own target

- **WHEN** a durable reservation or lease records the target or reference an executor action acts on
- **THEN** those fields retain their `executor_`-prefixed names
- **AND** the offering-mode selector on the same record does not, because its head noun is the mode

#### Scenario: Two adapters claim one offering mode

- **WHEN** composition registers two job executors for the same `offering_mode` and action pair
- **THEN** startup fails with both registrations identified and no server begins serving

#### Scenario: Two adapters claim one provider identity

- **WHEN** composition registers duplicate ownership for a fulfillment-provider identity
- **THEN** startup fails with both registrations identified and no server begins serving

#### Scenario: Provider and executor registrations coexist

- **WHEN** service composition registers job executors and fulfillment providers
- **THEN** each registration remains in its own namespace and provider availability does not select or replace a job executor

### Requirement: Ansible fulfillment adapter

The VM Ansible fulfillment adapter MUST execute only against the scheduler-selected `SettlementResource`. Before dispatch it MUST reject disabled or missing pools, pool/resource/provider mismatches, missing host identity, malformed VM requirements, and provider variables that collide with authoritative job inputs. Accepted operations MUST snapshot the resolved playbook and provider variables with the submitted job; the resolved playbook is the pool's `playbook_path` when the pool states one, and otherwise the service's `vm_playbook_path` as configured when the job is prepared. Create metadata MUST retain the exact `host_id` and `executor_target` (the guest provisioning named), and teardown MUST reuse those accepted values rather than infer them from a resource identifier. Provider-specific job states MUST map to the normalized fulfillment states `pending`, `succeeded`, `failed`, or `unknown`.

Reservation-governed VM shape is resolved from the committed reservation dimensions carried by the scheduled settlement resource. Caller-supplied sizing fields do not override or fill missing committed dimensions. For each dimension absent from the committed reservation, the adapter MAY apply the corresponding pool default; if neither a committed dimension nor a pool default exists, the provider input remains unset and the selected playbook or inventory supplies its own default. The pool-selected registered requirement delegate owns conversion from canonical VM dimensions into the selected playbook's variable names, units, and derived values.

A VM fulfillment request MUST NOT say how its guest is reached, and the adapter MUST refuse one that carries a `connectivity` field or any other field the request does not declare. Which relay a host dials is a durable property of the deployment, recorded on the relay a pool references, and MUST NOT be selectable per request: a request-supplied relay would make a fleet-wide fact depend on a caller's configuration and would let two requests for one host disagree about how that host is reached. The buyer-facing address and port are returned in the fulfillment result rather than supplied with the request. The refusal happens while the request is prepared, inside the transaction that would accept it, so a refused request is never stored and nothing it carried, such as a relay credential, is kept at rest.

#### Scenario: A request supplies relay configuration

- **WHEN** a fulfillment request's payload carries a `connectivity` field, such as a relay address, domain, or dashboard credential
- **THEN** validation reports the request invalid, `begin_fulfillment` refuses it, and no fulfillment is accepted, no job is dispatched, and the request is not stored

#### Scenario: Pool configuration changes after create dispatch

- **WHEN** an operator edits provider configuration after an Ansible create job is accepted
- **THEN** the accepted job retains the resolved configuration snapshot captured at dispatch

#### Scenario: Provider variables collide with job identity

- **WHEN** pool-supplied extra variables attempt to override an authoritative host, target, action, sizing, or executor field
- **THEN** validation rejects the operation before asynchronous dispatch

#### Scenario: VM teardown is dispatched

- **WHEN** teardown begins for an accepted VM fulfillment
- **THEN** the adapter targets the recorded `host_id` and `executor_target` from fulfillment metadata

#### Scenario: A committed dimension is present

- **WHEN** the scheduled settlement resource carries a committed VM dimension
- **THEN** the adapter translates that value through the pool-selected requirement delegate and ignores any conflicting caller-supplied sizing field

#### Scenario: A committed dimension is absent and the pool has a default

- **WHEN** the committed reservation omits a VM dimension and the resolved pool configures the corresponding default
- **THEN** the adapter uses the pool default for that dimension

#### Scenario: A committed dimension and pool default are both absent

- **WHEN** neither the committed reservation nor the resolved pool supplies a VM dimension
- **THEN** the adapter leaves the corresponding provider input unset so the selected playbook or inventory may supply its own default

#### Scenario: A VM pool states no playbook

- **WHEN** a VM job is prepared for a pool whose provider configuration states no `playbook_path`
- **THEN** the job's stored parameters carry the service's `vm_playbook_path` as configured at preparation

### Requirement: Generic provisioning has one package owner

Generic provisioning service and client paths MUST resolve from the top-level
provisioning category. VM-domain packages MUST contain only concrete adapters
and assets and MUST NOT expose generic aliases or compatibility distributions.

#### Scenario: Package ownership is inspected

- **WHEN** repository package, import, image, and manifest references are
  inspected
- **THEN** generic compute provisioning resolves only from the top-level
  provisioning category and domain packages contain only their concrete
  adapters and assets

### Requirement: Persisted VM leases use provider contracts

When a persisted VM lease is represented in the fulfillment aggregate, the
selected resource SHALL resolve through host and resource-pool configuration.
The VM target SHALL be derived from the consistent persisted VM and executor
target fields, and known create or teardown job identifiers SHALL be retained
in provider metadata. Any prepared teardown operation SHALL be produced by the
VM Ansible provider's `prepare_teardown` contract using the snapshotted pool
configuration rather than by constructing provider payload JSON independently.

#### Scenario: A persisted VM lease resolves through provider configuration

- **WHEN** a persisted VM lease is represented in the fulfillment aggregate
- **THEN** its selected resource, VM target, and any prepared teardown operation
  are derived through host and resource-pool configuration and the provider
  contract rather than reconstructed independently

### Requirement: Lease release and fulfillment teardown have separate retry ownership

Lease lifecycle SHALL own the reservation's `releasing` and terminal release states, final capacity return, and release notification. Fulfillment convergence SHALL own teardown dispatch, provider polling, retry, and recovery through `torn_down` or `teardown_failed`. An operator lease retry SHALL re-observe the same fulfillment aggregate and SHALL NOT create a second teardown operation. Capacity SHALL remain held until the fulfillment reaches `torn_down` or an explicit force-release occurs.

#### Scenario: Failed teardown is requeued without duplicate teardown

- **GIVEN** a reservation is `releasing` and its fulfillment is `teardown_failed`
- **WHEN** fulfillment convergence requeues teardown and an operator retries lease release
- **THEN** both paths SHALL continue using the same `fulfillment_id`
- **AND** any rerun of the teardown is submitted by the fulfillment's provider under that `fulfillment_id`, never by lease lifecycle
- **AND** capacity SHALL remain unavailable until that aggregate reaches `torn_down`

### Requirement: Provisioning shape comes from committed capacity

A fulfillment provider MUST derive reservation-governed resource shape from the dimensions carried by the scheduled settlement resource -- which reflect what was actually scheduled, bounded by but not necessarily equal to the capacity reservation (see `openspec/specs/site-capacity/spec.md#requirement-committed-dimensions-remain-authoritative-through-scheduling`). It MUST NOT use caller-supplied fulfillment fields as fallback values for that shape.

For an Ansible-backed VM pool, provider configuration identifies both the playbook and a registered requirement delegate. The adapter resolves the delegate through an allowlisted registry. The delegate validates that the committed canonical VM dimensions are representable by the playbook and translates them into the playbook's variable names, units, and derived values. Resource-pool configuration MUST NOT load arbitrary Python import paths.

#### Scenario: Provider derives shape from the scheduled resource, not caller-supplied fields
- **WHEN** a fulfillment provider prepares a create operation for a scheduled settlement resource
- **THEN** it derives the provisioned shape from that resource's own committed dimensions, not from any shape fields the caller's fulfillment request happens to carry

### Requirement: Bare-metal inventory binds an existing provider pool

The compute provisioner MUST import configured Resource Pool definitions before
importing host definitions. A bare-metal host MAY name its exact pool through
`pool_id`; the host import MUST reject an unknown pool and MUST preserve that binding
on create and update. A capacity declaration's explicit `bare_metal_publication`
view MUST carry the declaration's own pool. The `bare_metal.ansible` provider accepts no pool-local
playbook, inventory-group, credential, or executor-target configuration; the one
field its pool configuration accepts is `relay_id`, the compute family's relay
reference: execution uses service-owned configuration and the scheduler-selected Physical
Resource, and a bare-metal job's stored parameters carry the service's
`bare_metal_playbook_path` as configured when the job is prepared. The operator MUST register that Physical Resource and its explicit
`bare_metal_publication` view through the authenticated capacity administration
surface before the host is publishable.

#### Scenario: A fresh site's host document binds to a bare-metal pool

- **WHEN** startup imports a `bare_metal.ansible` pool and then a host definitions document whose entry names that pool
- **THEN** the durable host row retains the exact pool id, and an unknown pool id fails the import and startup rather than leaving the host unplaced or assigning another pool

#### Scenario: Publication retains the inventory pool binding

- **GIVEN** a bare-metal host is bound to a configured provider pool
- **AND** the capacity declaration naming that host is in the same pool
- **WHEN** the compute service projects its explicit `bare_metal_publication` view
- **THEN** the view's `pool_id` is that pool, taken from the declaration

#### Scenario: Publication carries the declaration's pool

- **GIVEN** a capacity declaration with an enabled `bare_metal_publication` in a configured provider pool
- **WHEN** the compute service projects its explicit `bare_metal_publication` view
- **THEN** the view's `pool_id` is the declaration's pool

#### Scenario: Pool-local executor configuration is supplied

- **WHEN** a `bare_metal.ansible` pool's `provider_config` contains any field other than `relay_id`
- **THEN** validation rejects the pool before it can authorize or dispatch fulfillment

#### Scenario: The bare-metal playbook setting changes after a grant is prepared

- **WHEN** `bare_metal_playbook_path` changes after a grant or reclaim job is prepared
- **THEN** the job runs the playbook its stored parameters carry, and a job prepared afterwards carries the new one

### Requirement: A bare-metal publication view is built from its capacity declaration

A capacity declaration's bare-metal publication view SHALL take its Physical
Resource identity, pool, host, physical host identity, capacity, and availability
from that declaration alone, and SHALL NOT read a host inventory record. Its host
identity, physical host identity, access methods, and availability are delivery
terms: the view SHALL carry them only as the declaring pool's backing delegate passes
them, so a capacity-backed pool's view carries all of them and an unbacked pool's view
carries none, and SHALL be built and validated through the bare-metal domain's shared
view carrier with that pool's backing. The view builder SHALL hold no branch on backing
of its own, and the view SHALL carry no backing label.

The view builder SHALL NOT raise on a declaration's content. A declaration whose
publication is enabled but from which no valid view can be built — a capacity-backed
declaration naming no host or no access methods, a missing or invalid allocation mode,
a missing physical host identity, or a capacity or capability key the view may not
publish — SHALL be projected without the view, with a `publication_view_problems`
entry for the view naming why, and every other entry in the generation SHALL be
unaffected. A declaration in an unbacked pool whose publication is enabled SHALL be
projected with the view whether or not it names a host.

#### Scenario: An enabled publication names no host

- **GIVEN** a capacity declaration in a capacity-backed pool with an enabled
  bare-metal publication and no host
- **WHEN** the resource-pool projection is produced
- **THEN** the declaration is projected without the bare-metal view and with a
  `publication_view_problems` entry for it, and every other entry in the generation is
  unaffected

#### Scenario: An enabled publication declares no access methods

- **GIVEN** a capacity declaration in a capacity-backed pool with an enabled
  bare-metal publication that names a host and declares no access methods
- **WHEN** the resource-pool projection is produced
- **THEN** the projection succeeds, the declaration is projected without the bare-metal
  view, and its `publication_view_problems` entry names the missing access methods

#### Scenario: The named host is not registered

- **GIVEN** a capacity declaration in a capacity-backed pool with an enabled
  bare-metal publication naming a host that has no registered record
- **WHEN** the resource-pool projection is produced
- **THEN** the view is produced and carries the declaration's host

#### Scenario: An unbacked declaration names no host

- **GIVEN** a capacity declaration in an unbacked pool with an enabled bare-metal
  publication and no host
- **WHEN** the resource-pool projection is produced
- **THEN** the view is produced carrying the resource's identity, pool, capacity, and
  capabilities, and no host identity, access methods, or availability

#### Scenario: An unbacked declaration names a host

- **GIVEN** a capacity declaration in an unbacked pool with an enabled bare-metal
  publication naming a host and access methods
- **WHEN** the resource-pool projection is produced
- **THEN** the view carries neither the host identity nor the access methods

### Requirement: Signed payment receipts gate selected-site execution

VM and bare-metal payment stages MUST load the accepted mandate from shared `negotiation_threads.settlement_data` beside exact `agreement_bytes` and verify the matching service-signed receipt before producing verified SettlementEvidence or any protected physical effect. Physical delivery MUST consume that evidence and the accepted domain/site binding, never compare mechanism IDs or create payment escrow/obligation rows. Restart MUST revalidate through the selected stage and reuse durable reservation and fulfillment identities rather than buyer-supplied routing or current listing state.

#### Scenario: Receipt is pending or mismatched

- **WHEN** the seller cannot verify a matching signed receipt
- **THEN** it reports retryable pending or rejects invalid evidence without provisioning or creating access

#### Scenario: Bare-metal receipt is verified

- **WHEN** payment settlement succeeds for an accepted bare-metal Agreement
- **THEN** reservation, fulfillment, result retrieval and teardown continue against that Agreement's selected-site authority

### Requirement: Bare-metal role tables own settlement choices

Bare-metal buyer and seller roles MUST each declare exactly their supported settlement entries. Acceptance hooks and seller settlement MUST resolve the Agreement's mechanism through the seller table; buyer purchase MUST use its buyer table. Payment-only buyer support MUST NOT imply seller-only mechanisms are supported by that buyer. Common physical delivery MUST receive verified evidence, not select a mechanism.

#### Scenario: Bare-metal buyer supports payment only

- **WHEN** discovery presents payment and seller-supported Alkahest options
- **THEN** the buyer selects only its declared compatible entry without hardcoding payment in purchase control flow

#### Scenario: Seller supports introduction instead of physical delivery

- **WHEN** its declared contact-exchange stage settles an accepted introduction
- **THEN** the fused stage retains introduction evidence and no physical reservation, access grant or payment is required

### Requirement: Bare-metal obligation servicing follows the accepted seller entry

Each bare-metal seller entry MUST declare its own obligation servicing: the
continuation the settlement servicing worker runs when an obligation becomes ready
and when it ends. The runtime MUST compose servicing only for entries that provide
it, and the worker's hooks MUST resolve the entry from the accepted Agreement of the
obligation's `agreement_ref`, not compare the obligation's mechanism with concrete
mechanism IDs. An obligation whose mechanism differs from its Agreement's, or whose
entry composes no servicing, MUST be refused before any servicing effect. An entry
whose obligations need no servicing, such as contact exchange whose reveal binds the
obligation, MUST decline explicitly.

#### Scenario: An Alkahest obligation becomes ready

- **WHEN** the servicing worker reports an Alkahest obligation ready
- **THEN** the hook resolves the Alkahest entry from the accepted Agreement and only
  that entry's lifecycle starts delivery

#### Scenario: An obligation names another mechanism than its Agreement

- **WHEN** a serviced obligation's mechanism differs from its accepted Agreement's
- **THEN** the hook refuses it and no entry's servicing acts

### Requirement: Bare-metal evidence is independent of escrow rows

Bare-metal settlement stages MUST persist accepted-Agreement-bound SettlementEvidence by negotiation ID. Fulfillment and status MUST read that record's verified status/reference, not accept an escrow row as alternative proof or interpret a chain-name sentinel. Established identity/source evidence MUST be conflict-protected. Incompatible evidence/lifecycle schemas MUST require explicit database reset without legacy payment-row copying or fallback. Before protected recovery effects, the selected stage MUST revalidate authoritative source evidence; an Alkahest journal's materialization identity alone MUST NOT authorize physical delivery.

#### Scenario: A legacy payment sentinel is presented

- **WHEN** an escrow row names `arkhai.payments.v1` as its chain but no verified negotiation evidence exists
- **THEN** it authorizes no physical effect and status does not treat it as payment verification

#### Scenario: Bare-metal delivery resumes from evidence

- **WHEN** a verified accepted negotiation is resumed without an escrow row
- **THEN** fulfillment uses its existing selected-site lifecycle and durable physical identity without creating a replacement reservation

#### Scenario: Accepted evidence conflicts

- **WHEN** a record is reused with another mechanism, Agreement digest or established reference
- **THEN** the write fails before capacity, access or provider mutation

#### Scenario: Materialized Alkahest source is no longer active

- **WHEN** recovery finds reclaim or collection in progress or completed, a non-ready mechanism status, or chain evidence no longer matching the accepted obligation
- **THEN** it refuses before reservation, fulfillment, access or teardown effects

### Requirement: Physical payment fulfillment recovers on accepted evidence

Retries and restart recovery MUST recheck accepted receipt evidence and converge on the same reservation and physical operation. VM's local provisioning-progress row MAY use the negotiation ID but MUST NOT turn the transaction into a chain escrow, settlement plan, or obligation.

#### Scenario: Verified VM provisioning restarts

- **WHEN** foreground work or recovery resumes verified payment progress
- **THEN** the existing convergence lease and durable physical fulfillment ID prevent duplicate delivery

### Requirement: Host registry records the connection port

The host registry MUST record the SSH port the provisioner connects to for each host, defaulting to 22. The registry is the authority for how a host is reached — address, user, key material, and port — and every execution path MUST derive its connection from a rendered inventory rather than constructing one, so that a host reached through a reverse tunnel, a NAT forward, or a bastion is reachable by every operation without any of them being changed individually.

Rendered inventories MUST emit `ansible_port` for every host, including hosts on the default port, so that a rendered inventory states what the registry holds rather than leaving the default implied by an absent line.

An `ansible_port` supplied through the INI input format MUST be preserved rather than discarded. A value that is not a port number between 1 and 65535 MUST cause its entry to be rejected rather than replaced with a default, because a substituted port produces an unreachable host whose failure resembles a network fault rather than a bad inventory line.

The registry MAY also record a tenant-facing port, `public_port`, for a host. The port is optional on an SSH connection. A connection submission MUST state its version; the host contract carries no default. A rendered inventory MUST emit `public_port` for a host whose record states one, and MUST NOT emit it for a host whose record states none. A host whose record states no tenant-facing port MUST be stored with no `public_port` field, not even a null one. A `public_port` supplied through the INI input format MUST be preserved, and a value that is not a port number between 1 and 65535 MUST cause its entry to be rejected, as for `ansible_port`. A connection built from the INI format or the typed connection factory MUST use the served SSH connection version.

#### Scenario: A host is registered on a tunnel port

- **WHEN** a host is registered with an SSH port other than 22
- **THEN** the recorded port is returned by the host endpoints and appears as `ansible_port` in every rendered inventory for that host

#### Scenario: A host is registered without a port

- **WHEN** a host is registered with no SSH port supplied
- **THEN** the registry records port 22 and rendered inventories state it explicitly

#### Scenario: An inventory file supplies a port

- **WHEN** an INI inventory carrying `ansible_port` is imported
- **THEN** the port is stored against the host and survives to the rendered inventory the provisioner connects with

#### Scenario: An inventory file supplies a malformed port

- **WHEN** an INI inventory entry carries an `ansible_port` that is not a port number between 1 and 65535
- **THEN** that entry is rejected with a warning naming the host, other entries in the same file are still imported, and no host is registered with a substituted port

#### Scenario: An inventory file supplies a tenant-facing port

- **WHEN** an INI inventory entry carrying `public_port` is imported
- **THEN** the port is stored against the host and appears as `public_port` in the rendered inventory for that host

#### Scenario: An inventory file supplies a malformed tenant-facing port

- **WHEN** an INI inventory entry carries a `public_port` that is not a port number between 1 and 65535
- **THEN** that entry is rejected with a warning naming the host, other entries in the same file are still imported, and no host is registered with a substituted or missing tenant-facing port

#### Scenario: A host is registered with no tenant-facing port

- **WHEN** a host is registered or imported with an `ssh` connection that states no tenant-facing port
- **THEN** it is stored at the served version with no `public_port` field, and its rendered inventory carries the connection's own address and port

#### Scenario: A version-1 or unversioned connection is submitted

- **WHEN** a host is submitted with an `ssh` connection at a version the registry does not serve, or stating no version
- **THEN** an unsupported submission is refused naming the version served; an
  unversioned submission is refused as missing its required `version`; and nothing is
  stored

### Requirement: Relays are administered resources

A relay is a durable resource, not pool configuration. The provisioning service MUST record each relay's rendezvous address, rendezvous port, port allocation window, admission token, and grant-signing key as one row, and resource pools MUST reference a relay rather than restating its address, window, token, or key.

A relay's rendezvous address and port taken together MUST be unique, so that one rendezvous cannot be recorded twice under different identities. Because a `tcp` proxy's remote port binds a listening socket on the relay itself, two pools referencing one relay draw from a single port namespace; recording the window on the relay is what prevents two pools from allocating within that namespace under different bounds.

A relay MUST be creatable, readable, and updatable through the provisioning API without redeploying the service, so that adding a rendezvous is an operator action against a running system.

#### Scenario: Two pools reference one relay

- **WHEN** two resource pools reference the same relay
- **THEN** both draw allocations from that relay's single recorded window, and neither pool can configure a different window for it

#### Scenario: A duplicate rendezvous is recorded

- **WHEN** a relay is created with an address and port already recorded by another relay
- **THEN** the request is rejected rather than creating a second identity for one rendezvous

#### Scenario: A relay moves to a new address

- **WHEN** a relay's recorded address is updated
- **THEN** every port lease held against that relay remains associated with it, rather than becoming unreferenced

#### Scenario: A relay is added after deployment

- **WHEN** an operator creates a relay through the API against a running service
- **THEN** a pool may reference it and allocate against it without the service being redeployed

### Requirement: Relay admission tokens are confidential at rest and on read paths

A relay's admission token MUST be encrypted at rest using the deployment's configured encryption key, so that the stored value is not a usable credential without a key held outside the database.

Configuration read paths MUST NOT return the token. This applies to every read surface, including pool and relay read endpoints, exported configuration documents, and the configuration comparison used to reconcile a definition document against stored state. A separate, explicitly named execution read path MAY return the decrypted token, and only fulfillment dispatch may use it.

A write that omits the token MUST preserve the stored value. Only an explicit token value replaces one, so that an update changing an unrelated field cannot destroy the credential.

#### Scenario: A relay is read through the API

- **WHEN** a relay or a pool referencing it is retrieved or exported
- **THEN** no admission token appears in the response, and the response indicates whether a token is configured

#### Scenario: A fulfillment job is dispatched

- **WHEN** the adapter builds job inputs for a VM creation against a relay-backed pool
- **THEN** the token is obtained through the execution read path and reaches the job, and is not obtained from a read path serving API responses

#### Scenario: An unrelated field is updated

- **WHEN** a relay or pool is updated with a request that omits the token
- **THEN** the stored token is unchanged

#### Scenario: Stored state is inspected directly

- **WHEN** a relay row is read from the database without the deployment's encryption key
- **THEN** the recorded token is ciphertext and cannot be used to admit a client

### Requirement: A relay binding is fixed for a lease's life

The relay a delivery reaches its buyer through MUST be recorded on its port lease at allocation, and that record — not the pool's current configuration — MUST be the authority for which relay that delivery uses, for a VM guest and a bare-metal grant alike. Teardown, reclaim, and reconciliation MUST read the lease. Resolving the relay from pool configuration at teardown would target the wrong relay after any rebinding, releasing a port that was never bound there and leaving bound the one that was.

A pool's relay reference determines which relay a newly created delivery receives. It MUST NOT change the relay of a delivery that already exists.

A host's pool assignment, a pool's relay reference, and a relay's address or port MUST NOT change while any affected host holds an active lease, unless the relay is the same on both sides of the change. The buyer holds a rendezvous address and a port; both are delivered, and a remote port is not portable between relays, so a rebinding that moved existing deliveries would strand every buyer on the affected hosts and request ports the new relay may already have leased.

Rebinding is therefore drain-then-change: disabling a pool already excludes it from new scheduling without invalidating existing workloads, so an operator disables, waits for leases to clear, rebinds, and re-enables. A change on the relay's side — its address or port, or its token — drains the relay instead, since it affects every pool referencing it: the operator disables the relay, waits until it reports drained, makes the change, and re-enables it. A refusal under this rule MUST state the drain at the scope that clears it: the pool for a pool's relay reference or a host's pool, the relay for a relay's address, port, or token.

#### Scenario: A pool's relay reference is changed while VMs are running

- **WHEN** an operator changes a pool's relay reference and a host in that pool holds an active lease
- **THEN** the change is rejected, naming the host and the lease it holds

#### Scenario: A bare-metal pool's relay reference is changed during a lease

- **WHEN** an operator changes the relay reference of a bare-metal pool whose host holds an active grant's lease
- **THEN** the change is rejected, naming the host and the lease it holds

#### Scenario: A pool's relay reference is changed after draining

- **WHEN** the same change is made once no host in the pool holds an active lease
- **THEN** it is accepted, and subsequently created deliveries are allocated on the new relay

#### Scenario: A host moves between pools sharing one relay

- **WHEN** a host is reassigned to a pool referencing the same relay as its current pool, whichever provider each pool uses
- **THEN** the move is accepted regardless of active leases, because no delivered connection string changes

#### Scenario: A relay is repointed while it carries leases

- **WHEN** a relay's address or port is updated and it holds an active lease
- **THEN** the update is rejected, and the refusal tells the operator to disable the relay, wait until it reports drained, make the change, and re-enable it

#### Scenario: A pool's relay reference change is refused

- **WHEN** a change to a pool's relay reference is rejected because a host in the pool holds an active lease
- **THEN** the refusal tells the operator to disable the pool, wait for its leases to be released, make the change, and re-enable it

#### Scenario: A VM is torn down after its pool was rebound

- **WHEN** teardown or reclaim runs for a delivery whose pool now references a different relay
- **THEN** the relay recorded on the delivery's lease is used, and the port is released against it

### Requirement: Relay admission tokens are resolved at execution

A relay's admission token MUST NOT be written into an accepted operation's persisted parameter snapshot, and MUST NOT appear in any job status or job list response. Job parameters are persisted unencrypted and are returned by the job endpoints, so a token placed among them is neither protected at rest nor withheld from a read.

An accepted operation MUST carry the relay reference and the leased remote port. The relay's address and admission token MUST be resolved immediately before the job's variables are written, so that a token rotated after acceptance takes effect on the next execution, including a retry of a job accepted before the rotation.

A relay that is absent, or holds no token at execution, MUST fail the job as a configuration error rather than a retryable one, because a retry against unchanged configuration fails identically. A disabled relay MUST NOT fail a job that holds a lease on it, whether the job adds the delivery's proxy or removes it: disabling a relay drains it, and a drain lets every leased delivery run to its end.

The rendered variables file holds the decrypted token and MUST have the same lifetime and access restrictions as other decrypted secret material on the execution path.

#### Scenario: A job's status is retrieved

- **WHEN** a job dispatched against a relay-backed pool is retrieved through the job endpoints
- **THEN** no admission token appears in the returned parameters

#### Scenario: Stored job parameters are inspected

- **WHEN** the persisted parameters of an accepted operation are read directly from the database
- **THEN** they carry the relay reference and remote port, and no token

#### Scenario: A token is rotated between acceptance and execution

- **WHEN** a relay's token is rotated after a job is accepted and before it executes
- **THEN** the job executes with the rotated token

#### Scenario: A relay becomes unusable between acceptance and execution

- **WHEN** the referenced relay is absent or holds no token when the job executes
- **THEN** the job fails as a configuration error and is not retried

#### Scenario: A relay is disabled between acceptance and execution

- **WHEN** the relay a job's lease names is disabled after the job is accepted and before it executes
- **THEN** the job executes, whether it creates the delivery or tears it down

### Requirement: Relay port leases are unique per relay

The provisioning service MUST allocate a delivery's relay port from the referenced relay's window before dispatch, record the allocation against that relay, the host, and the owning reservation, and pass the port to the job as an input. The playbook MUST apply the port it is given and MUST NOT select one.

Fulfillment preparation MUST allocate through the acceptance transaction's
session. The port lease, accepted fulfillment, and prepared operation MUST commit
or roll back together. It MUST NOT allocate through an independent write
transaction while acceptance is open. Standalone allocation remains available to
callers that own no acceptance transaction.

A port lease MUST be unique on the relay and the remote port. The host is recorded as an attribute of the lease and MUST NOT form part of its uniqueness, because the listening socket is bound on the relay rather than on the host, and two hosts sharing a relay share one port namespace.

Only released lease rows may be reused, and a released port MUST NOT be reissued until the expiry of the grant signed for its last lease plus the configured reuse margin has passed, so that a copied grant cannot register a port another host now holds. The margin MUST be read when a port is selected, so that a changed margin applies to leases already released. A relay checks a grant's expiry on its own clock with no leeway, so the relay's and the provisioning service's clocks MUST be kept synchronised, with skew below the margin ([`adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers the difference"](../../../docs/guidance/engineering/adversarial-design.md#where-two-clocks-must-agree-the-party-that-depends-on-it-covers-the-difference)). The provisioning service MUST refuse to start with a reuse margin that is not positive, which no clock skew can stay below, or with a negative grant expiry grace, which would expire a grant before its lease's scheduled end. A stale free-port observation MUST NOT reassign an active lease; allocation MUST retry a conflicting claim without rolling back other writes in the caller's transaction.

A lease MUST be released with its reservation's capacity, in the transaction that releases it, whatever path releases it, and MUST NOT be released on a fulfillment state alone. A failed creation may leave a guest running with its tunnel bound, so its port is held with its capacity: until a compensating teardown reaches `torn_down` and the capacity is released, or until an operator verifies the host and forces the release. A periodic reconciliation MUST release leases whose reservation has been released beyond a grace period, as a backstop rather than as the primary mechanism.

Allocation MUST be idempotent for one owner: allocating twice for the same fulfillment MUST return the lease already held rather than issuing a second port.

A pool whose referenced relay has no usable allocation window MUST be rejected before dispatch rather than producing a delivery with no external route.

#### Scenario: Two hosts share a relay

- **WHEN** a port is leased for a delivery on one host and a delivery on a second host requests an allocation from the same relay
- **THEN** the second allocation selects a different port, rather than reissuing a port already bound on that relay

#### Scenario: A VM creation fails before teardown would run

- **WHEN** a VM's fulfillment fails, including after its provider reported the create succeeded
- **THEN** its port lease is held with its capacity, and is released only in the transaction that releases that capacity, after a compensating teardown or an operator's forced release

#### Scenario: A release path is missed

- **WHEN** a lease's reservation has been released beyond the grace period and the lease is still held
- **THEN** reconciliation releases it

#### Scenario: An accepted fulfillment allocates twice

- **WHEN** allocation runs a second time for a fulfillment that already holds an active lease
- **THEN** the existing lease is returned and no second port is issued

#### Scenario: Validation is requested

- **WHEN** a fulfillment request is validated rather than accepted
- **THEN** no port is leased and no durable state is written

#### Scenario: Preparation rejects after leasing a port

- **WHEN** fulfillment preparation leases a relay port and a later check rejects the request
- **THEN** no port lease, accepted fulfillment, or prepared operation is committed
- **AND** a corrected request may be accepted without an orphaned port

#### Scenario: A stale scan names an occupied port

- **WHEN** allocation attempts to claim a port another owner already holds
- **THEN** that owner's lease remains intact and allocation selects another free port
- **AND** the caller's other pending writes remain committable

#### Scenario: A relay is configured with no usable window

- **WHEN** a fulfillment is requested against a pool whose relay has no usable allocation window
- **THEN** the request is rejected before dispatch rather than creating a delivery with no route

#### Scenario: A lease is cut short

- **WHEN** a lease ends before its scheduled end and its port is released
- **THEN** the port is not issued to another lease until the released lease's grant expiry plus the reuse margin has passed, and allocation meanwhile selects another free port

#### Scenario: The reuse margin is raised

- **WHEN** the reuse margin is raised after a lease was released
- **THEN** that lease's port is held until its grant expiry plus the raised margin

#### Scenario: A timing setting would defeat the protection it configures

- **WHEN** the provisioning service is configured with a reuse margin of zero or less, or a negative grant expiry grace
- **THEN** it refuses to start, naming the setting

### Requirement: Relay definitions are imported from a mounted document

The provisioning service MAY be configured with a path to a relay definition document. When present, the service MUST import it, creating and updating the relays it names.

The document MUST NOT carry credentials. A relay entry MAY name which key of the deployment's secrets profile holds its admission token. That key MUST be read only when the relay is created, and MUST NOT be re-read on a later import, so that a token rotated through the API is never overwritten by a document that still names the key holding the old one.

An import MUST fail, naming the key, when an entry names a profile key the profile does not carry, rather than creating a relay with an empty token.

A relay MUST remain usable after the document that established it is removed or the path unset. Establishing a relay from a document and administering it through the API are the same relay, not two.

#### Scenario: A deployment starts with no operator action

- **WHEN** a deployment is applied carrying a relay definition document and a secrets profile holding the named token key
- **THEN** the named relay and the pools referencing it are usable without any API call by an operator

#### Scenario: A token is rotated and the document is later reconciled

- **WHEN** a relay's token is rotated through the API and the definition document is subsequently edited and reconciled
- **THEN** the rotated token is retained rather than reset to the value at the named profile key

#### Scenario: A named profile key is missing

- **WHEN** a definition document entry names a profile key the secrets profile does not carry
- **THEN** the import fails naming that key, and no relay is created with an empty token

#### Scenario: The document is unmounted

- **WHEN** the relay definition document is removed and the service restarts
- **THEN** relays established from it remain present and enabled, and pools referencing them continue to dispatch

### Requirement: Passthrough binding cannot strand a host

Host preparation MUST NOT render a machine unreachable. A device is assigned to guests by binding a PCI address, never a vendor/device identifier: an identifier matches every device presenting it anywhere in the machine, including devices in IOMMU groups no decision considered.

Passthrough viability MUST be audited before any binding is configured, and the audit MUST be read-only so it is safe to run against a machine nothing else has touched. A GPU whose IOMMU group contains a network controller, a storage controller, the device carrying the host's default route, or the device carrying its root filesystem MUST be reported unavailable rather than bound, because assigning it would require assigning that device with it.

An absent or disabled IOMMU MUST fail closed. "No groups because the IOMMU is disabled" and "groups assessed, no conflicts found" MUST be distinguishable outcomes, and only the second may result in a device being bound.

Bindings MUST be applied while an operator or automation holds a live connection to the host, and MUST NOT be persisted across reboots until they have been applied and verified on that machine. A reboot may enable the IOMMU, which claims no device; it MUST NOT carry a device binding that has not been verified.

Declared GPU capacity MUST count devices that can be assigned to a guest, not devices present, so a host does not publish capacity no fulfillment can satisfy.

Passthrough boot configuration — the IOMMU kernel arguments, passthrough module loading, the rescue boot entry, and GPU detection — MUST be applied only to a host on which a GPU is present, unless the operator explicitly enables or disables it for that host. Presence MUST be decided without the IOMMU, from each PCI device's class and vendor: a display or 3D controller from a vendor whose GPUs are passed through. The passthrough audit cannot decide it, because it assesses nothing until the IOMMU is enabled and enabling the IOMMU is part of this configuration; a display controller's class alone cannot either, because a server's management controller and a virtual machine's emulated display present it. Binding still follows only an assessable audit, and is attempted only where this configuration is applied, since binding applies through what it installs. A host with no GPU present has its boot configuration left as it was, because changing the boot of a machine reachable only over its network buys nothing and risks the machine. An override value other than enabling, disabling, or leaving the decision to presence MUST fail preparation, naming the value.

#### Scenario: A GPU shares its group with a host-critical device

- **WHEN** the audit finds a GPU whose IOMMU group contains the device carrying the host's default route
- **THEN** that GPU is reported unavailable with the blocking device named, no binding is configured for it, and any GPU in a clean group on the same host is still bindable

#### Scenario: The IOMMU is not enabled

- **WHEN** the audit runs on a host exposing no IOMMU groups
- **THEN** it reports that viability cannot be assessed, distinctly from reporting no conflicts, and no device is bound

#### Scenario: A binding is applied

- **WHEN** audited bindings are applied
- **THEN** they are applied with a live connection to the host, every audited address is confirmed bound, the device carrying the default route is confirmed to hold the driver it held beforehand, and only then is the binding made to persist across reboots

#### Scenario: A binding fails

- **WHEN** applying a binding fails
- **THEN** the failure is reported, the host remains running and reachable, virtualization remains available, and the affected device is not counted as capacity

#### Scenario: A host has no GPU

- **WHEN** host preparation runs on a host with no GPU present — including one whose only display controller is a management controller's or an emulated one — and the operator has not enabled passthrough
- **THEN** its kernel command line, module loading, and boot entries are unchanged, no GPU-detection service is installed, and preparation otherwise completes

#### Scenario: A GPU host's IOMMU starts disabled

- **WHEN** host preparation runs on a host with a GPU present whose IOMMU is not yet enabled, and the operator has not disabled passthrough
- **THEN** passthrough boot configuration is applied, enabling the IOMMU on the next boot, and no device is bound until an audit after that boot can assess it

#### Scenario: The operator forces passthrough configuration

- **WHEN** the operator enables or disables passthrough configuration for a host
- **THEN** preparation applies or skips it as instructed, whatever is present, and the audit's findings still decide which devices may be bound

#### Scenario: The override names an unknown value

- **WHEN** the operator's passthrough override is neither enabled, disabled, nor left to presence
- **THEN** preparation fails before changing the host, naming the value

### Requirement: A host has one identity name

A host's identity MUST be named `host_id` on every interface that names it: the
host registry, a capacity declaration's host link, reservation execution references,
fulfillment metadata, job parameters, lease APIs, playbook variables, and published
listings. No such interface MAY name that identity `name`, `vm_host`, `machine_id`, or
any other domain-prefixed spelling. The address the provisioner connects to is the
host's `ssh_host`. The stable identity of a physical machine across
hosts is a distinct concept and MUST keep its own name.

#### Scenario: A VM reservation binds to a host

- **WHEN** a VM reservation is admitted against a declaration delivered through a host
- **THEN** its execution reference names that host as `host_id`

#### Scenario: A bare-metal listing is published

- **WHEN** a bare-metal listing is published for a declaration delivered through a host
- **THEN** the listing names that host as `host_id` under the listing kind that
  carries it, and names the physical machine separately as `physical_host_id`

#### Scenario: Two hosts share one physical machine

- **WHEN** one physical machine is registered as a VM host and as a bare-metal node
- **THEN** each has its own `host_id`, and both declarations carry the same
  `physical_host_id` so cross-mode accounting sees one machine

### Requirement: Execution inventory comes only from the registered host record

The inventory an execution path hands to its executor SHALL be rendered from the
registered host record named by the selected settlement resource, and from no
other source. A host name with no registered host record SHALL fail the operation
before any playbook or executor command runs. A host definitions document SHALL
only populate host records; no execution path SHALL read a document or a file as an
inventory, and no execution path SHALL target a host named only by a request, a
capacity declaration, or a document entry that was not applied.

#### Scenario: Dispatch names an unregistered host

- **WHEN** fulfillment dispatch reaches an execution path for a host name with no
  registered host record
- **THEN** the operation fails before any playbook runs, and no fallback inventory
  is consulted

#### Scenario: A static inventory file names the host

- **GIVEN** a file, or a host definitions document that was refused, naming a host
  that has no registered host record
- **WHEN** an execution path runs for that host name
- **THEN** it fails exactly as it would with no such file or document present

#### Scenario: A changed host definitions document registers its hosts

- **WHEN** the provisioning service starts with a changed host definitions document
- **THEN** the hosts it names are registered, and later execution renders from
  those records

### Requirement: The tenant-facing host address falls back to the connection address

Where an execution path derives a tenant-facing address for a host, it SHALL use
that host record's configured tenant-facing address when one is set, and otherwise
the record's connection address; and it SHALL use the record's configured
tenant-facing port when one is set, and otherwise the record's connection port. A
tenant-facing port SHALL be a port number between 1 and 65535. It SHALL NOT read
either from a configured inventory file. A bare-metal grant's delivery endpoint is
its host's tenant-facing address and port with the tenant account its job created.

#### Scenario: A host has no tenant-facing address

- **GIVEN** a registered host record with a connection address and no
  tenant-facing address
- **WHEN** a tenant's connection details are produced for that host
- **THEN** they carry the connection address

#### Scenario: A host is reached by tenants on another route

- **GIVEN** a registered host whose connection reaches it through a tunnel on one
  address and port, and whose record names a tenant-facing address and port
- **WHEN** a bare-metal grant on that host succeeds
- **THEN** the delivery's endpoint is the tenant-facing address and port, and not the
  tunnel's

#### Scenario: A host names a tenant-facing address and no tenant-facing port

- **WHEN** a tenant's connection details are produced for a host whose record names a
  tenant-facing address and no tenant-facing port
- **THEN** they carry the tenant-facing address and the connection port

### Requirement: Capacity definitions are imported from a mounted document

A compute provisioner MUST reconcile a configured capacity-definitions document
before serving requests, under the same digest contract as resource-pool
definitions: the provisioner records the digest of the document it last reconciled
at startup and applies a document only when the current one differs. The digest MUST
be recorded in the same transaction as the apply. A process start MUST NOT be treated
as a submission: reapplying an unchanged document would revert capacity administration
performed through the API since the last import.

An operator-submitted import through the capacity-definitions import API MUST
reconcile regardless of the recorded digest and MUST NOT record a digest.

Every import MUST upsert the declarations the document names and MUST leave every
declaration the document does not name unchanged. A declaration naming a resource
pool that does not exist MUST fail the whole import, naming the pool, with nothing
applied. A configured document that cannot be read or applied MUST fail startup
rather than be skipped silently, and the startup import MUST run after resource-pool
definitions and host definitions.

A document entry MUST state a declaration with the registration contract's own fields
and MUST replace the whole declaration it names, exactly as a registration request
does. The document MUST NOT accept the legacy scalar unit total, MUST require each
entry's resource type rather than defaulting it, and MUST reject unknown fields.
Document validation MUST be strict: a value of the wrong type, such as a quoted
number, MUST be reported as a structural problem rather than coerced.
Document validation MUST report every structural problem it finds, each with its
location, rather than stopping at the first. A document with any structural problem
MUST NOT be evaluated against stored state.

An import MUST compare each entry with the stored declaration before writing, and an
entry equal to the stored declaration MUST write nothing and emit no capacity event,
so reconciling an unchanged or reformatted document does not advance the capacity
version. A refusal only stored state can decide (an unknown pool, a host already
named by an unnamed declaration, a pool move under a live obligation) MUST come from
the same rules registration enforces. For a structurally valid document every such
refusal MUST be reported, and any
refusal MUST leave the whole import unapplied with no digest recorded. The import API
MUST offer a validate-only mode that reports the problems and the planned changes
without applying either.

#### Scenario: Capacity definitions change between restarts

- **WHEN** an operator edits the configured capacity-definitions document and
  restarts the provisioner
- **THEN** the edited declarations are applied, rather than being ignored because
  declarations already existed

#### Scenario: An unchanged document is present at restart

- **GIVEN** capacity has been administered through the API since the last import
- **WHEN** the provisioner restarts with the same capacity-definitions document
- **THEN** no reconciliation occurs and the API administration survives

#### Scenario: An operator explicitly imports an unchanged document

- **WHEN** an operator submits through the import API a document whose digest matches
  the recorded one
- **THEN** the document is reconciled anyway, because the operator has asked
- **AND** the recorded startup digest is unchanged

#### Scenario: A document stops naming a declaration

- **WHEN** a document is imported that omits a declaration an earlier document, the
  API, or derivation created
- **THEN** that declaration remains as it was, including its enabled state

#### Scenario: A declaration names an unknown pool

- **WHEN** a capacity-definitions document names a resource pool that does not exist
- **THEN** the import fails naming the pool, no declaration from the document is
  applied, and no digest is recorded

#### Scenario: A document is reapplied unchanged

- **WHEN** an import names declarations identical to the stored ones
- **THEN** no declaration is written and no capacity event is emitted
- **AND** the import reports them as unchanged

#### Scenario: An entry omits an optional field

- **WHEN** a document entry names an existing declaration but omits its host or
  attributes
- **THEN** the declaration is replaced as a registration request would replace it,
  and the omitted fields are cleared rather than retained

#### Scenario: A document has several problems

- **WHEN** a document carries an unknown field, a missing resource type, and two
  entries naming the same host
- **THEN** the import reports all three with their locations and applies nothing

#### Scenario: An entry quotes a quantity

- **WHEN** a document entry states a capacity quantity as a quoted number, such as
  `gpu_count: "8"`
- **THEN** the import reports a structural problem at that quantity's location
  and applies nothing

#### Scenario: A document has structural and stored-state problems

- **WHEN** a document has an unknown field in one entry and names an unknown pool in
  another
- **THEN** the unknown field is reported and the unknown pool is not, because stored
  state is not consulted for a structurally invalid document
- **AND** nothing is applied

#### Scenario: A later entry is refused by stored state

- **WHEN** an import's earlier entries are acceptable and a later entry would move a
  resource that holds a live obligation to another pool
- **THEN** the refusal is reported, no entry from the document is applied, and no
  digest is recorded

#### Scenario: An operator validates a document

- **WHEN** an operator submits a document to the import API in validate-only mode
- **THEN** the response reports the problems and the planned creations, updates, and
  unchanged entries
- **AND** nothing is applied

#### Scenario: Configured document is missing

- **WHEN** a capacity-definitions path is configured but no document exists there
- **THEN** startup fails rather than proceeding with stale or absent declarations

#### Scenario: No capacity definitions are configured

- **WHEN** no capacity-definitions path is configured
- **THEN** startup proceeds and declarations come only from derivation and the
  administration surface

### Requirement: Storefront teardown goes through lease termination

A storefront requesting teardown of a delivered lease MUST request it through the site's
storefront-role lease termination, the same release path lease expiry takes, and MUST
NOT begin fulfillment teardown or release a site reservation directly. A repeated
termination request MUST return the same releasing or released lease. The storefront
MUST learn that capacity was released only from the site's capacity-released callback.

#### Scenario: Buyer requests bare-metal teardown

- **WHEN** a buyer requests teardown of a delivered bare-metal lease at the storefront
- **THEN** the storefront terminates the lease at the site, which begins the lease's
  fulfillment teardown, and the storefront makes no site release call of its own

#### Scenario: Teardown is requested twice

- **WHEN** the storefront repeats termination for a lease already releasing or released
- **THEN** the site returns that lease unchanged and starts no second teardown

### Requirement: Job execution resolves its executor by offering mode and action

Compute provisioning MUST own the table that selects the executor running a job, keyed by
the job's `offering_mode` and the action its executor runs, populated by adapter
bundles, and MUST reject a duplicate `(offering_mode, action)` registration at startup.
Each entry MUST be one complete job executor that executes a job and returns a
normalized outcome and cancels through its own handle; the job engine, not the executor,
knows when a job has finished. The job engine MUST resolve
each job's executor through that table and MUST NOT know how a job runs: no playbook,
fact, inventory, process identifier, or SSH vocabulary, and no domain's parameter
construction. Job persistence and the pre-execution host lookup MUST be independent of
which executor runs. Under the mock profile an adapter MUST register a mock executor for
its own offering mode only.

#### Scenario: A bare-metal access job runs

- **WHEN** a job with offering mode `bare_metal` and a grant or reclaim action runs
- **THEN** it runs through the executor the bare-metal bundle registered, and its result
  is interpreted by bare metal's codec whether that executor is real or mock

#### Scenario: Two bundles claim the same executor key

- **WHEN** two adapter bundles register an executor for the same offering mode and action
- **THEN** compute provisioning refuses to start

### Requirement: Compute provisioning owns the job and host authorities

Compute provisioning MUST own durable physical-execution jobs — their identity, state,
route key, `host_id`, retry counts and timing, scheduling, cancellation through the
executor and its opaque handle, logs, and results and credentials, persisted and served as
`ResultEnvelope` and `CredentialEnvelope` — and operational host registration — host
identity, enabled state, pool association, a connection envelope whose secrets it holds
only in a protected form, and the lookup made immediately before execution, which yields
an immutable execution-host value. An executor MUST decide whether its failure is retryable
and MUST redact what it reports; the job authority decides whether and when a retry
happens. Shared execution technology MAY own the mechanics of invoking a prepared
execution: process lifecycle, transient inventory rendering, redaction, failure
classification, and connectivity probes. The site authority MUST reference a host only
by `host_id` and MUST NOT own provisioning connection information. The provisioning
service's composition root MUST build exactly one job authority and one host authority
and supply both to every adapter runtime; no adapter runtime builds or owns either. The
root supplies the connection codecs a deployment supports, and a domain contributes its
host pool-change hooks as declarations the root merges. Every change of a registered host's
pool MUST go through those hooks, whether it arrives as a host update, in an imported
inventory, or in a host definitions document, and assigning a host the pool it already has
is not a move. A hook MAY refuse a
move; a refused move MUST leave every host the operation names unchanged, and a provisioning
route MUST answer it as a conflict (409). A placed host given a new connection without a
move, by a host update, an imported inventory, or a host definitions document, MUST likewise
go through the connection-change hooks the root merges; a refused connection change MUST leave every host the operation names
unchanged, and a provisioning route MUST answer it as a conflict (409). The host definitions
import route instead reports either refusal among its document's problems, coded
`pool_change_refused`, as "A host definitions document is validated whole and carries no
credential" states.

#### Scenario: A host changes pool

- **WHEN** an operator moves a registered host to another pool
- **THEN** the host authority records it and notifies subscribers, and a domain's
  dependent state (such as VM relay rebinding) reacts through that notification

#### Scenario: An imported inventory moves a host a subscriber protects

- **WHEN** an operator imports an inventory that moves a host, whose VM tunnels a buyer
  holds, to a pool dialling another relay
- **THEN** VM's hook refuses the move, the import answers 409, and no host the inventory
  names is created or changed

#### Scenario: An executor reports a non-retryable failure
- **WHEN** a job's executor returns a failure it classifies as not retryable
- **THEN** the job fails without another attempt, whatever attempts remain under the retry policy

#### Scenario: A VM and a bare-metal job are in flight

- **WHEN** both run at once
- **THEN** one job engine and one host registry serve both, and neither domain's adapter
  holds either

### Requirement: A cancelled job stays cancelled

Once a job is cancelled, no outcome its executor reports later MAY change its state. A
cancellation requested before the executor reports its cancellation handle MUST take
effect when the handle is reported.

#### Scenario: A running job is cancelled and its execution then completes

- **WHEN** an operator cancels a running job and its executor afterwards reports success
- **THEN** the job remains cancelled and records no result or credentials from that outcome

#### Scenario: A job is cancelled before its executor reports a handle

- **WHEN** cancellation is requested before the executor has reported a handle
- **THEN** the executor is asked to cancel through the handle as soon as it is reported

### Requirement: Host connections are typed by their implementation's codec

A host's connection MUST be held as a connection envelope (a kind, a version, public
fields, and protected values) whose kind names the codec of the implementation
distribution that supports it. Compute provisioning MUST NOT define per-kind connection
fields; it validates an envelope through its codec. An executor MUST receive an immutable
execution-host value, not the persistence record, and MUST refuse a connection kind it
does not support.

A codec MUST validate the public fields it defines strictly, for every submission alike
— the host API, an INI import, and a host definitions document: a value of the wrong
type, such as a quoted number, MUST be refused rather than coerced.

A deployment MUST register one codec per kind, and each codec serves one version;
composition MUST refuse two codecs for one kind. The `ssh` codec serves version 3. A
connection MUST be built by the codec of its own kind, at the version that codec serves.
A connection at a kind no codec serves, or at another version than its kind's codec
serves, MUST be refused naming the kinds or the version that is served. A reader of a
stored connection MUST check its kind and version before reading its fields, and MUST
refuse a version it does not serve rather than read it as another, so a host stored at a
version no longer served runs no work until it is submitted again at the served version.
Such a submission MUST carry forward a protected value it still needs and does not
resubmit, whatever the previous connection's version, as opaque material it neither
reads nor decrypts. A stored connection MUST NOT be rewritten to another version except
by a submission that states that version or by a recorded migration whose mapping from
the stored version is exact; no reader upgrades a stored connection. The provisioning
migration chain MUST rewrite every host's `ssh` connection stored at version 1 to
version 2, and every one stored at version 2 to version 3, each with the same public
fields and protected values, version 3 stating no `host_keys`; a job holds no copy of a
connection, reading its host's when it is dispatched.

#### Scenario: A compute domain needs another connection kind

- **WHEN** a domain's executor reaches its targets by a means other than SSH
- **THEN** an implementation distribution adds a codec for that kind, and neither the host
  authority's model nor the executor contract changes

#### Scenario: A connection quotes a number

- **WHEN** a host is submitted through the host API with an `ssh` connection whose
  `ssh_port` is the string `"2222"`
- **THEN** the submission is refused naming the field, and nothing is stored

#### Scenario: A connection states a version no codec serves

- **WHEN** a host is submitted with an `ssh` connection at a version other than the one the
  registered `ssh` codec serves
- **THEN** the submission is refused naming the version served, and nothing is stored

#### Scenario: A stored connection is at an unsupported version

- **WHEN** an execution path reads a stored connection whose version its codec does not
  serve
- **THEN** it refuses the connection before any playbook runs, rather than reading it
  under another version's fields

#### Scenario: A host stored at an earlier version is submitted again at version 3

- **WHEN** a host stored at an `ssh` version no longer served, whose key is protected,
  with no key file, is updated with a version-3 connection that restates its public
  fields and submits no key
- **THEN** the host is stored at version 3, its protected key is kept unchanged, and work
  runs against it again

#### Scenario: A host stored at an earlier version with a key file is submitted again at version 3

- **WHEN** a host stored at an `ssh` version no longer served, whose key is a file, is
  updated with a version-3 connection restating its public fields, `key_path` included
- **THEN** the host is stored at version 3 with the same key file; an update omitting
  `key_path` names no key and is refused

#### Scenario: A host stored at version 1 is submitted again at version 2

- **WHEN** a host stored at `ssh` version 1 is updated with a version-2 connection
- **THEN** the submission is refused naming version 3, the version served, and the
  stored host is unchanged

#### Scenario: A host stored at version 1 with a key file is submitted again at version 2

- **WHEN** a host stored at `ssh` version 1 whose key is a file is updated with a
  version-2 connection restating its public fields, `key_path` included
- **THEN** the submission is refused naming version 3, and the stored host is unchanged

#### Scenario: A host stored at version 1 is imported again

- **WHEN** an inventory naming a host stored at an `ssh` version no longer served is
  imported
- **THEN** the host is stored at version 3 with the connection and key its entry names

#### Scenario: A provisioning database holding version-1 connections is migrated

- **WHEN** the provisioning migration command runs against a database with hosts stored
  at `ssh` versions 1 and 2 and a queued create job and a queued teardown job naming
  those hosts
- **THEN** the hosts are stored at `ssh` version 3 with the same public fields and
  protected values and no `host_keys`, each marked pending adoption, the jobs are
  unchanged, and the create and the teardown run against version-3 connections when
  they are dispatched

#### Scenario: A version-1 connection's fields are not valid at version 2

- **WHEN** the provisioning migration finds a host's stored `ssh` version 1 connection
  whose public fields are invalid at version 2
- **THEN** the migration fails naming the host, and nothing is rewritten

### Requirement: Connection secrets stay protected

Connection secrets MUST be persisted, stored, and passed to executors only in a protected
representation (a scheme and its ciphertext). A secret submitted with a host's
connection MUST be turned into a protected value by that connection kind's codec before
it is persisted, and the submitted secret MUST NOT be stored, returned, or logged. The
host authority MUST treat a protected value as opaque and MUST NOT encrypt or decrypt it.
It MUST return a protected value only through its internal reads for execution and for an
executor's readiness, and MUST keep it out of every other read and every API, logging, and
error surface. Only a connection codec MAY decrypt a protected value: just in time for
execution, or in memory to check that it decrypts when an executor's readiness is
reported, the plaintext then discarded at once and never written to storage. Plaintext
MUST stay confined to the submitting request, the codec, and the transient storage the
connection requires for execution.

#### Scenario: A host is registered with an embedded key

- **WHEN** an operator registers a host whose `ssh` connection submits a private key
- **THEN** the `ssh` codec protects it, the host authority stores only the protected
  value, and its responses name the protected value and its scheme without the ciphertext

#### Scenario: A job runs against a host with an embedded key

- **WHEN** an executor runs a job against that host
- **THEN** it receives the protected envelope, and only the `ssh` codec decrypts the key,
  into transient storage removed when execution ends

#### Scenario: Readiness checks a host with an embedded key

- **WHEN** system status is read while that host is enabled
- **THEN** the Ansible readiness component receives the protected envelope through the host
  authority's internal read, the `ssh` codec decrypts the key in memory only, nothing is
  written to storage, and the component's detail carries no plaintext or ciphertext

### Requirement: Provisioning adapters import neither each other nor the deployed service

A compute provisioning adapter MUST NOT depend on or import another provisioning
adapter or the deployed provisioning service, including under `TYPE_CHECKING`. It
receives its collaborators from composition. No neutral provisioning module MAY import a
domain's operator client; compatibility flows from a domain client to the neutral
contract.

#### Scenario: Package boundaries are checked

- **WHEN** the import-boundary check runs
- **THEN** neither the VM nor the bare-metal provisioning adapter imports
  `compute_provisioning_service` or the other adapter, and no `compute_provisioning`
  module imports `vm_provisioning_operator`

### Requirement: Domains contribute their inventory views

A domain view in the site's resource-pool projection, whether attached to a projected
resource or to a pool, MUST be produced by a projection the domain's adapter contributes.
The provisioning service MUST NOT name a domain's view, its source attributes, or its
provider configuration. Each projection MUST declare the view identifiers it produces and
the declaration attributes it consumes, a consumed attribute MUST NOT appear in the neutral
projected attributes, and composition MUST refuse a view identifier or consumed attribute
declared by two projections.

A projection producing a resource view MUST receive the context of the resource's pool —
its provider and its resolved declarations, the backing delegate among them — alongside
the resource's declaration, through the compute provisioning layer's view protocol. The
provisioning service MUST resolve that context in its own resource pass, from the pool
records it reads there through the shared declaration resolver, and MUST NOT interpret
it; the site kit MUST NOT carry pool state into the resource pass. A
contributed projection MUST NOT raise on a declaration's content: it MUST return, beside
the views it built, the problems that kept it from building a view it declares, and the
provisioning service MUST carry them on the projected resource as
`publication_view_problems`, keyed by view identifier. The site kit's resource-pool
projection MUST carry that field when present, as it carries `publication_views`, without
reading or interpreting it.

#### Scenario: A third domain contributes a view

- **WHEN** a domain contributes a projection producing a resource view under its own
  identifier
- **THEN** projected resources carry that view without any change to the provisioning
  service

#### Scenario: Two projections claim one view

- **WHEN** two contributed projections declare the same view identifier
- **THEN** composition refuses to start

#### Scenario: A resource view depends on its pool's backing

- **WHEN** a contributed projection builds a resource view for a resource whose pool
  declares itself unbacked
- **THEN** the projection receives that pool's backing delegate and the provisioning
  service makes no decision on backing itself

#### Scenario: A projection cannot build a view

- **WHEN** a contributed projection cannot build its view from one declaration's content
- **THEN** the resource-pool projection is served, that resource carries the projection's
  problem under `publication_view_problems`, and no other resource is affected

### Requirement: Domain routes are bound through accessors

A provisioning adapter that contributes routes MUST supply them as router factories
taking zero-argument accessors for its collaborators, and MUST NOT import the deployed
service's composition module to find them. A route whose collaborator is not yet
composed MUST answer 503.

#### Scenario: A route is mounted before composition

- **WHEN** the service mounts an adapter's routes before its lifespan has composed the
  adapter's collaborators
- **THEN** the routes resolve them through the accessors at request time, and a request
  arriving before composition answers 503

### Requirement: What is held for a reservation is returned with its capacity

A domain resource held for a reservation's lifetime, such as a relay port, MUST be
returned in the transaction that releases the reservation's capacity, whether the
release guard permits it or an operator forces it, and never on a fulfillment state
alone. The provisioning service MUST NOT name the resource, and a failing return MUST
abort the release.

#### Scenario: A failed fulfillment holds its port

- **WHEN** a VM's fulfillment fails and the release guard refuses its capacity
- **THEN** its relay port stays held until the capacity is released, after a compensating teardown reaches `torn_down` or an operator forces the release, which returns both

#### Scenario: An abandoned hold returns a port leased before dispatch

- **WHEN** the release guard abandons an `assigned` aggregate whose create was prepared and leased a relay port
- **THEN** the port is returned in the ledger's transaction, not left to reconciliation

### Requirement: Relay administration admits only the administrator

The relay routes MUST admit only the administrator role: creating, reading, updating,
enabling, disabling, and rotating the token of a relay are operator infrastructure, and no
storefront calls them.

#### Scenario: A storefront signs a relay request

- **WHEN** a request to a relay route is signed under the seller role
- **THEN** it is refused before reaching relay administration

### Requirement: Job-backed fulfillment is the compute family's

A fulfillment provider that executes through the job authority MUST be the compute
family's: it submits, reads status, resolves the provisioned resource, and assembles the
delivery. A domain MUST contribute only its codec and its preparation, which turns a
settled resource into a job and a create job's parameters into its teardown. A job-backed
fulfillment MUST produce one provisioned resource, the one its `executor_target` names.

#### Scenario: A domain prepares a job

- **WHEN** a domain's preparation returns a job for a settled resource
- **THEN** the family submits it, tracks it, and delivers its result, with no further domain code

#### Scenario: Teardown undoes what create ran

- **WHEN** a job-backed fulfillment's teardown is prepared
- **THEN** the domain receives the parameters its create job ran with, and a fulfillment whose create job is missing fails preparation as a configuration error

### Requirement: Jobs are submitted against a registered host

Every job MUST be submitted through the compute family's job submission, which MUST
refuse a host that is not registered. A fulfillment's create MUST also refuse a disabled
host; a teardown or an operator's job MUST NOT. A fulfillment job's operation id MUST
derive from its contract's idempotency key; an operator's job keeps its request's
operation id.

#### Scenario: A disabled host holds a fulfillment

- **WHEN** a host is disabled while a fulfillment on it is active
- **THEN** that fulfillment's teardown is submitted, and a new create on the host is refused

### Requirement: Jobs are correlated by capacity reservation

A fulfillment's job MUST record the capacity reservation it serves, and no job MAY record
a deal reference, because a deal's commercial identity does not cross the provisioning
boundary for correlation. The job list MUST filter by capacity reservation and MUST NOT
filter by escrow.

#### Scenario: An operator finds a deal's jobs

- **WHEN** a seller maps a buyer's negotiation to its capacity reservation and filters the job list by it
- **THEN** the deal's jobs are returned, whatever settlement mechanism the deal used

### Requirement: A create succeeds only with readable delivery evidence

A codec MUST report a create job's result as the compute family's create result: the
delivery evidence (the endpoints to connect to and when access became ready), or none
when the output cannot say, and a detail mapping of non-secret operator data.

A result fact printed by a compute role MUST be read through the compute family's one
fact reader, whatever display format the Ansible callback uses: the fact printed by a
`debug: var:` task in JSON form, or else a JSON document printed by a `debug: msg:`
literal block whose `action` is the action the job's domain expects. The reader MUST
read each literal block alone, as the indented lines following its `msg:` key, and MUST
NOT read past the block's end into later output. A block that is not a JSON object, a
document with no `action`, and a document naming another action MUST be ignored and
MUST NOT be taken as the job's fact. When several documents name the expected action,
the last is the fact. When none does, the fact MUST be absent, and the job's result
carries no evidence. The reader MUST NOT log a block's content.

A codec MUST yield evidence only from a fact that names the job's action, that matches
the target, host, tenant account, and physical machine its domain's job parameters name
and its role prints, and that reports success. A fact that matches anything else MUST
yield no evidence, with a detail naming what did not match. A create job reported
succeeded MUST NOT make its fulfillment active unless its evidence is valid; otherwise
the fulfillment MUST fail. The family MUST NOT read or deliver the detail.

#### Scenario: A create job's evidence is unreadable

- **WHEN** a create job succeeds but its result carries no valid delivery evidence
- **THEN** its fulfillment fails, and its capacity is held as for any failed create

#### Scenario: A relay-backed VM is delivered

- **WHEN** a VM is created behind a relay
- **THEN** its delivery's endpoint is the relay's address and leased port, not its host's

#### Scenario: A grant's output is printed in the YAML callback format

- **WHEN** a bare-metal grant succeeds and its output prints the access fact in the
  callback's YAML format, with the same fact as JSON in a `debug: msg:` block
- **THEN** the job's result carries the delivery evidence, and its fulfillment becomes
  active

#### Scenario: Output names another job's host or tenant

- **WHEN** a grant's printed fact names a host or tenant account other than the job's
- **THEN** the result carries no evidence and its fulfillment fails, its detail naming
  the mismatch

#### Scenario: Output carries only another action's document

- **WHEN** a grant's output carries a `debug: msg:` document naming another action and
  no fact for the grant
- **THEN** no fact is read, and its fulfillment fails for lack of evidence

#### Scenario: A non-JSON block precedes another task's JSON

- **WHEN** a grant's output carries the play's human-readable summary block, or an
  unreadable block, followed by a later task's JSON document
- **THEN** the unreadable block is ignored without adopting the later document, and
  only a document naming the grant's action can be its fact

#### Scenario: A VM create's fact names another guest

- **WHEN** a VM create's printed fact names a guest other than the job's target
- **THEN** the result carries no evidence and its fulfillment fails, its detail naming
  the mismatch

### Requirement: Delivery says how to reach what was provisioned

A fulfillment's delivery MUST carry only the endpoints to connect to, the credentials
issued, each by role with an allowlisted set of fields, and when access became ready. It
MUST NOT carry a provisioner-side path, an address internal to a host, a deal reference,
a lease window, or a credential field outside the allowlist.

#### Scenario: A VM is delivered

- **WHEN** a VM fulfillment becomes active
- **THEN** its delivery carries the tenant's endpoint and credentials, and not the guest's internal address or a key path on its host

### Requirement: Provisioning names what it provisions

Provisioning MUST name the resource a job creates, deriving the name from the capacity
reservation so a retry names the same resource, and the name MUST satisfy every use the
resource's playbooks make of it. A storefront MUST NOT supply it, and a request naming one
MUST be refused. The lease's target MUST be the one the reservation's fulfillment recorded.

#### Scenario: A lease reports its target

- **WHEN** a VM fulfillment becomes active
- **THEN** the lease reports the guest its fulfillment named, without a storefront naming it

#### Scenario: A VM guest is named

- **WHEN** a VM create is prepared for a capacity reservation
- **THEN** the guest is named `tenant-` and the first 24 hex characters of a UUIDv5 of the
  reservation's identifier, the same on every retry
- **AND** the name is a valid hostname label, contains no other guest's name, and uses only
  lowercase letters, digits, and a hyphen
- **AND** stripped to letters and digits it is a login of at most 32 characters starting
  with a letter, which `useradd` accepts

#### Scenario: A fulfillment request names a guest

- **WHEN** a VM fulfillment request names a guest
- **THEN** it is refused, and nothing is prepared

#### Scenario: A fulfillment accepted earlier is requested again

- **WHEN** a request is repeated for a fulfillment whose create was already prepared
- **THEN** the fulfillment keeps the name its create was prepared with

### Requirement: Every provisioning route admits the administrator

Every route on the provisioning service's route table MUST admit the `admin` role, in
addition to any other role it admits, since every resource the service holds — hosts,
relays, leases, jobs, and the capacity and pools it hosts — is its operator's. A route
contract a domain contributes that does not admit `admin` MUST be refused when the table
is assembled.

#### Scenario: An operator calls a storefront route

- **WHEN** a request signed by the provisioning administrator calls a route that also
  admits the seller, such as lease termination or fulfillment begin
- **THEN** it is authorized as it would be for the seller

#### Scenario: A domain contributes a seller-only route

- **WHEN** a domain declares a route whose roles omit `admin`
- **THEN** the provisioning service refuses to assemble its route table

### Requirement: Leases have one family surface that records and releases

Compute provisioning MUST serve every offering mode's leases through one route surface
returning the neutral lease view: get, list, terminate, release-oversight, retry-release,
and force-release. Get and terminate MUST admit the seller and the administrator; list,
release-oversight, retry-release, and force-release MUST admit the administrator only. No
lease route writes a lease. A lease MUST be addressed by its capacity reservation identifier;
the list MAY filter by lease status and offering mode and MUST NOT filter by a deal's
commercial identity or by host. A lease route MUST NOT deliver: no lease route grants
access, creates a workload, or submits provider work, and a domain MUST NOT add or
override lease routes. A domain MAY extend what a lease reports only by contributing a
versioned projection.

#### Scenario: An operator lists bare-metal leases

- **WHEN** an administrator lists leases filtered by offering mode `bare_metal`
- **THEN** the response carries every bare-metal lease as the neutral lease view

#### Scenario: A storefront asks for the lease list

- **WHEN** a request signed as the seller calls the lease list
- **THEN** it is refused, and the storefront reads its own leases by reservation id

#### Scenario: Bare-metal access is granted

- **WHEN** a bare-metal deal is delivered
- **THEN** access is granted only through the fulfillment aggregate, and provisioning
  records the machine as the lease's target when the fulfillment becomes active

### Requirement: A lease's executor identity and evidence are fixed once recorded

No caller writes a lease. Commit MUST record a lease's window; provisioning MUST record its
executor target when the reservation's fulfillment becomes active, in the transaction that
makes it active, as the target that fulfillment recorded; the site's capacity API records
the lease's activation; and the lease lifecycle records release. A recorded target MUST NOT
be replaced. A target the data prevents recording (metadata naming no job-backed target, or
a reservation the site refuses) MUST NOT fail the fulfillment's activation; any other failure to record it MUST leave the fulfillment unactivated, for
convergence to retry. Convergence MUST keep recording the target of every active
job-backed fulfillment whose reservation records none, and MUST report each it cannot
record and each reservation that records a different target. No route MAY change a lease's executor identity, its start, or its create or
release handles once recorded, and its end MAY move only through the site authority's lease
truncation.

#### Scenario: A fulfillment becomes active

- **WHEN** a reservation's job-backed fulfillment becomes active
- **THEN** the reservation records the target that fulfillment acts on, in the same
  transaction, and its state and window are unchanged

#### Scenario: A target is already recorded

- **WHEN** a fulfillment becomes active on a reservation that already records another target
- **THEN** the recorded target is kept, the fulfillment still becomes active, and each
  convergence cycle reports the difference

#### Scenario: Recording the target fails for a reason other than the data

- **WHEN** recording the target fails while a fulfillment becomes active, other than for
  its data
- **THEN** the fulfillment stays unactivated, and a later convergence cycle activates it
  and records the target

#### Scenario: An active fulfillment's lease records no target

- **WHEN** a convergence cycle finds an active job-backed fulfillment whose reservation
  records no target
- **THEN** it records the target where it now can, and reports it where it cannot

#### Scenario: A lease body is posted

- **WHEN** a caller posts a lease to the lease routes
- **THEN** it is refused, and nothing is recorded

### Requirement: Execution readiness is reported in system status

The provisioning service's system status MUST report whether execution is mocked, as a
boolean for the deployment and per composed executor by offering mode, derived from the
composed executors rather than from deployment profiles, together with each contributed
readiness component's readiness and a versioned detail. A component that is not ready MUST
degrade the status. The status MUST NOT disclose a database URL or any credential.
Readiness MUST have no route of its own, and an execution implementation MUST contribute
its readiness rather than serve it. Once any Ansible executor is real, the Ansible
readiness component MUST refuse an enabled host's `ssh` connection exactly as execution
refuses it, reporting itself not ready with a reason naming the host, and MUST report
every other host as it would without it; it MUST skip a host of another connection kind.
The Ansible component's detail MUST be of kind `compute_provisioning.ansible.readiness` at
schema version 3. An embedded key's existence flag says whether it decrypts under
the configured key. A host whose stored connection execution refuses has no SSH key
entry. When any Ansible executor is real, each enabled SSH host without a pin or a
pending-adoption mark MUST make the component not ready, with the host named in its
reasons. Hosts marked for adoption MUST be listed in hosts_pending_key_adoption.
The absence of a pin for those hosts MUST NOT make the component unready.

#### Scenario: Every executor is mocked

- **WHEN** the service runs with every composed executor mocked
- **THEN** status reports execution as mocked, and lists each offering mode's executor as
  mocked

#### Scenario: A domain's playbook is missing

- **WHEN** the Ansible executor for one offering mode names a playbook that does not exist
- **THEN** the Ansible component reports that playbook and is not ready, and the status is
  degraded

#### Scenario: An enabled host is stored at an unserved connection version

- **WHEN** system status is read while an enabled host is stored at `ssh` version 1 and an
  Ansible executor is real, whether its key is a file that exists or a protected key that
  decrypts
- **THEN** the Ansible component is not ready, its reasons naming the host and the version
  served, and every other enabled host is reported as it would be without it

### Requirement: Host connectivity is probed by connection kind

A host connectivity check MUST run the probe registered for the host's connection kind and
return a neutral connectivity result. A host whose connection kind has no registered probe
MUST be refused. The probe's execution resources MUST be composed by the provisioning
service, not borrowed from a domain's runtime. The result MUST carry, for a kind whose
hosts present a key, a `host_key` member stating the endpoint, whether the host is pinned,
the presented key's type and fingerprint, and for a pinned host whether it matched and the
pinned fingerprints; that member MUST be null when the probe failed before the host
presented a key.

#### Scenario: A bare-metal host is probed

- **WHEN** an operator checks connectivity to a registered bare-metal host with an `ssh`
  connection
- **THEN** the `ssh` probe runs over the service's own runner and returns the neutral
  result with its `host_key` member

### Requirement: Delivery happens only through fulfillment

No provisioning route MAY submit delivery work (creating a workload or granting access) outside a fulfillment aggregate, for any offering mode. The provisioning service MUST NOT serve a generic executor-action route, and a domain MUST NOT contribute one.

#### Scenario: An operator looks for a direct grant

- **WHEN** an operator wants to grant bare-metal access or create a VM for a reservation
- **THEN** the only path is the reservation's fulfillment, and no provisioning route submits that work directly

### Requirement: An undelivered lease is released by what its fulfillment proves

A lease's release MUST follow the state of its reservation's fulfillment aggregate. Deciding
a release MUST NOT write: the reservation MUST be recorded `releasing`, with the fulfillment
as its release handle, before teardown is begun, so that a restart between the two resumes
the release from `releasing`, and a failure to begin teardown leaves it for the lease
lifecycle's next cycle. The lease stays `releasing` while its fulfillment's teardown is in
progress or a rerun of it is pending, until the grace period passes: a lease still
`releasing` after it MUST enter `release_failed` with the reason `teardown_timeout`, its
capacity held, whatever its teardown's progress. The grace period MUST run from when the
reservation entered `releasing`, not from the lease's end, and its default MUST exceed the
default job retries' backoff and the default reruns' spacing with room for the playbook
runs a teardown is expected to take, so that such a teardown succeeding on a retry or a
rerun is not timed out. A teardown that outlasts the grace period is timed out like any
other; an operator's retry-release then re-observes the same aggregate and releases the
lease once it is `torn_down`. When the site refuses one of the lifecycle's
writes because the reservation changed since it was read, the lifecycle MUST re-read the
reservation and leave it in the state another actor recorded; in particular, it MUST NOT
begin teardown after a refused move to `releasing`.

- An `active` aggregate MUST be torn down before capacity returns.
- An aggregate whose teardown has already begun — `teardown_dispatch_pending`, `tearing_down`, or `teardown_failed` — MUST have that teardown adopted, not a second one begun.
- A `torn_down` aggregate MUST return the capacity as a completed release.
- An absent, `assigned`, or `abandoned` aggregate MUST return the capacity directly, as a completed release, only when the reservation's provenance proves nothing was dispatched: no create handle on the reservation and no job bound to the reservation. An `assigned` aggregate MUST be abandoned only by a compare-and-set taken after the proof is checked, so a concurrent dispatch cannot outrun it and a refused release writes nothing.
- When the create is in flight (`dispatch_pending` or `dispatching`), the release MUST be remembered durably, with the reservation `releasing` and the fulfillment as its release handle, and teardown MUST begin once the aggregate reaches `active`, or once it reaches a compensable `failed`; the grace timeout MUST NOT run while the create is in flight.
- A `failed` aggregate is compensable when the provider reported its dispatched create failed (`provider_reported_failure`) and its durable provider metadata is the job-backed provider's, naming its create operation, job, host, and target. One compute-owned predicate MUST decide this, and the release decision, the release status, and the begin of teardown MUST all use it. A compensable aggregate MUST have its domain's ordinary teardown begun as a compensating teardown, the same way for every offering mode, and capacity returns only once the aggregate reaches `torn_down`. The begin MUST re-judge eligibility from the aggregate's state at that moment, not from an earlier decision.
- A compensating teardown records the failure reason `create_compensation`. A `torn_down` aggregate carrying that reason ended compensated; a `torn_down` aggregate carrying any other reason, or none, was delivered and torn down. A teardown failure of a compensating teardown MUST keep that reason and replace only the failure message, which therefore holds the latest diagnostic. The create job itself stays durable, with its status, result, and log; the fulfillment's earlier diagnostic is not kept verbatim, and the job's error MAY be empty, as for a create that succeeded without usable delivery evidence.
- When a compensable aggregate's provider cannot prepare its teardown, because its create job is missing or names another resource, beginning the teardown MUST be refused writing nothing, and the lease MUST enter `release_failed` with the reason `compensation_refused`, its capacity held. The failure MUST be recorded under the release handle the lifecycle recorded when it entered `releasing`, so that a refusal observed for one release cannot land on another. Any other failure to begin is transient: the lease stays `releasing`, and the lifecycle's next cycle retries it.
- Any other `failed` aggregate — quarantined, failed for metadata that cannot name its output, or carrying no or unreadable provider metadata — or an absent, `assigned`, or `abandoned` one without the provenance proof, MUST put the lease in `release_failed` for an operator to verify and force-release. An operator's retry-release of such a lease whose aggregate has since become compensable MUST begin the compensating teardown.
- Only a release of the lease — termination, expiry, or an operator's retry-release — begins a compensating teardown. A lease already `released` or `force_released` MUST NOT be revisited.
- A teardown observed as `teardown_failed` while the lease is `releasing` MUST keep the lease `releasing` while a rerun of the teardown is pending, as "A teardown that never started is run again under a new job identity, within a bound" decides, until the grace period passes, and MUST put the lease in `release_failed` once none is pending. An operator's retry-release MUST re-observe the same aggregate, and the lease then waits for any rerun pending.

The compute provisioning composition MUST supply the site authority's release guard, which permits freeing a reservation's capacity only for a `torn_down` aggregate or for an absent, `assigned`, or `abandoned` one whose provenance proof holds, and MUST check that proof in the transaction that frees the capacity. Every direct capacity return, whether by the lease lifecycle or by any caller of the site's release, MUST pass that guard; force-release remains the operator's recorded override.

#### Scenario: A committed lease whose fulfillment never began expires

- **WHEN** a lease's reservation was committed but its fulfillment was never dispatched, and the lease reaches its end
- **THEN** the assigned aggregate is abandoned, the capacity returns, and no teardown is attempted

#### Scenario: A lease is terminated while its create is in flight

- **WHEN** a lease is terminated while its fulfillment is `dispatching`
- **THEN** the reservation becomes `releasing` at once, survives a restart in that state, and its teardown begins when the aggregate reaches `active`

#### Scenario: A create failed

- **WHEN** a lease is released and its aggregate is `failed` after its provider reported the dispatched create failed, with provider metadata naming its create job
- **THEN** the lease becomes `releasing` with the fulfillment as its handle, the domain's teardown is begun as a compensating teardown recording `create_compensation`, and capacity returns only when the aggregate reaches `torn_down`

#### Scenario: A create in flight at termination then fails

- **GIVEN** a lease terminated while its fulfillment was `dispatching`, so its reservation is `releasing`
- **WHEN** the provider reports the create failed, leaving a compensable `failed` aggregate
- **THEN** the release status reports it ready for teardown, the lifecycle's next cycle begins the compensating teardown, and capacity returns only when the aggregate reaches `torn_down`

#### Scenario: A failed create cannot be compensated

- **WHEN** a lease is released and its aggregate is `failed` with no provider metadata, as a quarantined row, or for metadata that cannot name its output
- **THEN** the lease enters `release_failed`, no teardown is begun, and capacity stays held until an operator force-releases it

#### Scenario: A compensating teardown cannot be prepared

- **WHEN** a lease is released and its compensable aggregate's provider cannot prepare the teardown because the create job it names is missing
- **THEN** nothing is written to the aggregate, the lease enters `release_failed` with the reason `compensation_refused`, and capacity stays held

#### Scenario: A compensating teardown fails

- **WHEN** a compensating teardown reaches `teardown_failed` and no rerun of it is pending
- **THEN** the aggregate keeps the reason `create_compensation` with the teardown's diagnostic as its message, and the lease enters `release_failed` with capacity held, as for an active fulfillment's failed teardown

#### Scenario: A delivered fulfillment's teardown fails once and then succeeds

- **WHEN** an `active` fulfillment's teardown reaches `teardown_failed` and a later attempt reaches `torn_down`
- **THEN** the aggregate does not carry `create_compensation` and is not read as compensated

#### Scenario: Teardown fails while the lease is releasing

- **WHEN** a releasing lease's aggregate reaches `teardown_failed` and no rerun of its teardown is pending
- **THEN** the lease enters `release_failed` with capacity held, and an operator's retry-release re-observes the same aggregate

#### Scenario: A teardown that never started fails while the lease is releasing

- **WHEN** a releasing lease's aggregate reaches `teardown_failed` and a rerun of its teardown is pending
- **THEN** the lease stays `releasing`, and when the rerun reaches `torn_down` within the grace period the capacity is released without an operator

#### Scenario: A teardown succeeds on a job retry within the grace period

- **WHEN** a releasing lease's teardown job fails an attempt, is retried, and reaches `torn_down` within the grace period
- **THEN** the lease stays `releasing` throughout, and the capacity is released without an operator

#### Scenario: A teardown outlasts the grace period

- **WHEN** a releasing lease is still `releasing` after the grace period, its teardown in progress, a rerun of it pending, or its status unreadable
- **THEN** the lease enters `release_failed` with the reason `teardown_timeout` and capacity held, and an operator's retry-release re-observes the same aggregate

#### Scenario: A timed-out teardown later succeeds

- **GIVEN** a lease in `release_failed` with the reason `teardown_timeout`, whose teardown kept running past the grace period and has since reached `torn_down`
- **WHEN** an operator retries its release
- **THEN** the lease is released under the same fulfillment, and no second teardown is begun

#### Scenario: A failed lease's teardown has a rerun pending

- **GIVEN** a lease in `release_failed` whose aggregate is `teardown_failed` with a rerun of its teardown pending
- **WHEN** an operator retries its release
- **THEN** the lease becomes `releasing` under the same fulfillment, waits for the rerun, and is released when the aggregate reaches `torn_down`

#### Scenario: A storefront releases a delivered lease

- **WHEN** a storefront asks the site to release a reservation whose aggregate is `active`
- **THEN** the release guard refuses, the reservation keeps its capacity and state, and the lease is released only through its lifecycle

### Requirement: Host import belongs to the execution implementation that reads its format

A host-import route that reads an implementation's inventory format MUST be contributed by that implementation, with its route contract, route service, and typed client; the compute family's host routes MUST serve only format-neutral host administration and connectivity.

#### Scenario: Hosts are imported from an Ansible inventory

- **WHEN** an operator imports hosts from an Ansible INI inventory
- **THEN** the Ansible implementation's import route parses it and registers the hosts through the host authority, and the family's host route contracts name no inventory format

### Requirement: Lease release delegates to durable fulfillment teardown

For every offering mode, lease release SHALL initiate teardown through a narrow fulfillment-teardown port. The release adapter SHALL be provider-neutral, SHALL use the durable `fulfillment_id` as the release tracking identifier, and SHALL NOT submit or poll a provider job directly. Release-status lookup SHALL read fulfillment aggregate state and SHALL NOT be selected by the reservation's offering mode. Its one source beyond the aggregate SHALL be the compute-owned predicates the job-backed provider's state answers: whether a failed create is compensable, and whether a `teardown_failed` aggregate's teardown has a rerun pending, as "A teardown that never started is run again under a new job identity, within a bound" decides from the reservation's teardown jobs.

#### Scenario: Release status is read from the aggregate

- **WHEN** lease lifecycle reads release status for a VM or a bare-metal reservation
- **THEN** both reads go through the same status port to the fulfillment aggregate, whose teardown state decides the outcome, except that a `teardown_failed` aggregate whose rerun is pending reads as still tearing down

#### Scenario: Unexpected teardown submission failure remains diagnosable

- **WHEN** composition, persistence, or an unexpected implementation failure prevents teardown submission
- **THEN** the failure SHALL propagate to lease lifecycle handling and be recorded as `release_submit_error` rather than being converted to an absent job identifier

#### Scenario: A bare-metal lease expires

- **WHEN** a delivered bare-metal lease passes its end
- **THEN** release begins the bare-metal fulfillment's teardown, the aggregate leaves `active`, and capacity stays held until it reaches `torn_down`

### Requirement: A committed allocation's lease records its executor target
Market-managed leases MUST record the executor target on an existing committed site allocation, when the allocation's fulfillment becomes active; the lease window is the one its commit recorded. The allocation's offering mode is the one the site recorded when capacity was claimed, and executor-specific reference data such as a physical-host identity MUST stay with the fulfillment that delivered the workload rather than the lease.

#### Scenario: Bare-metal lease records its machine
- **WHEN** a bare-metal fulfillment granting access on a committed allocation becomes active
- **THEN** provisioning records the machine as the lease's target, and the allocation keeps its recorded `bare_metal` offering mode and committed window, with the physical-host identity staying in the fulfillment's metadata

#### Scenario: Teardown cannot begin after the release is recorded
- **WHEN** a lease is terminated and beginning its fulfillment's teardown fails
- **THEN** the lease is `releasing` with the fulfillment as its handle, and the lease lifecycle begins the teardown on a later cycle, including after a restart

### Requirement: A domain's service playbook setting is named for its domain

The provisioning service MUST read the VM playbook from `vm_playbook_path` and the bare-metal playbook from `bare_metal_playbook_path`, and MUST refuse to start when its configuration sets the retired `playbook_path`, naming `vm_playbook_path` as its replacement. No alias for the retired name is read.

#### Scenario: A configuration sets the retired key

- **WHEN** the provisioning service starts with `playbook_path` set in any configuration layer
- **THEN** startup fails with an error naming `vm_playbook_path`

#### Scenario: A configuration sets the VM playbook

- **WHEN** the provisioning service starts with `vm_playbook_path` set
- **THEN** VM jobs whose pool states no playbook are prepared with that path

### Requirement: A failure after authentication is answered signed

A provisioning authority, and the services the site kit hosts, MUST answer a
request that fails after it was authenticated — a route raising an unexpected
error — as `marketplace-identity` requires of every authority: with a signed 500 response carrying a fixed
detail that reveals nothing of the error, and MUST log the error itself. On a
route declared `RECORDED`, that response MUST be recorded as the request's
outcome, so an exact retry receives the same signed answer rather than an
unsigned one or an in-progress refusal; on a route declared `RERUN`, nothing is
recorded and an exact retry runs the route again.

#### Scenario: A route raises after authentication

- **WHEN** an authenticated request reaches a provisioning route that raises an
  unexpected error
- **THEN** the caller receives a signed 500 its typed client verifies, and the error is
  logged by the service

#### Scenario: The failed request is retried exactly

- **WHEN** the caller retries a failed request to a `RECORDED` provisioning route with
  the same request identity and body, within the retention
- **THEN** it receives the recorded signed 500 without the route running again

#### Scenario: The failed request to a re-run route is retried exactly

- **WHEN** the caller retries a failed request to a `RERUN` provisioning route with the
  same request identity and body
- **THEN** the route runs again and its answer is signed

#### Scenario: A route behind the site kit's middleware raises

- **WHEN** an authenticated request to the API-credits service reaches a route that
  raises an unexpected error
- **THEN** the caller receives a signed 500 its typed client verifies, and the error is
  logged by the service

### Requirement: Durable capacity-reservation settlement identity

The provisioning service MUST maintain exactly one durable fulfillment
aggregate for each accepted `capacity_reservation_id`. `begin_fulfillment`
MUST be idempotent by `capacity_reservation_id`: equivalent retries return the
same `fulfillment_id`, while conflicting reuse fails before provider command
submission.

#### Scenario: Equivalent fulfillment retry
- **WHEN** `begin_fulfillment` is repeated with an equivalent request for an
  already accepted capacity reservation
- **THEN** the existing `fulfillment_id` and state are returned and no second
  fulfillment aggregate is created

#### Scenario: Conflicting fulfillment retry
- **WHEN** the same capacity reservation is reused with conflicting selected
  resource, provider, requirements, or fulfillment identity
- **THEN** the request fails before any provider command is submitted

### Requirement: Separate scheduling and fulfillment acceptance

The provisioning service MUST expose scheduling and beginning fulfillment as
separate operations. Scheduling MUST accept a local `capacity_reservation_id`
and requirements that do not exceed the reservation, and MUST return the
selected settlement resource without beginning provider execution.
`begin_fulfillment` MUST resolve the durable scheduled assignment by
`capacity_reservation_id` and MUST NOT accept an arbitrary caller-selected
resource as authoritative.

#### Scenario: Resource selected before fulfillment
- **WHEN** the storefront schedules an active capacity reservation
- **THEN** the selected settlement resource is persisted and returned without
  submitting a provider command

#### Scenario: Unknown owning authority
- **WHEN** a site receives an unknown reservation, pool, or resource identifier
- **THEN** it rejects the request and does not forward, reinterpret, or fall
  back to another site

### Requirement: Atomic scheduling persistence

Capacity reassignment, where required for fair scheduling, and durable
settlement-record creation or transition MUST commit in one database
transaction. A changed requirement MUST supersede the capacity reservation
rather than mutate an accepted assignment under the same identifier.

#### Scenario: Crash during assignment transaction
- **WHEN** scheduling fails before the transaction commits
- **THEN** neither the capacity movement nor the settlement assignment is
  visible

#### Scenario: Reservation requirements change
- **WHEN** requirements change after an assignment is accepted
- **THEN** the original reservation is superseded and a new reservation is
  scheduled rather than mutating the existing assignment

### Requirement: Fulfillment and provisioned-resource identities

`begin_fulfillment` MUST return a durable `fulfillment_id`. A fulfillment MUST
support zero or more provisioned-resource outputs, each with a globally unique
`provisioned_resource_id` and an optional domain-specific reference. Whole
fulfillment status and teardown MUST use `fulfillment_id`; cross-domain
contracts MUST NOT use VM-specific identifiers as the generic teardown
identity.

#### Scenario: Multi-resource fulfillment representation
- **WHEN** one fulfillment creates multiple independently identifiable outputs
- **THEN** all outputs are represented under the same `fulfillment_id` with
  distinct `provisioned_resource_id` values

### Requirement: Versioned prepared provider operations

Before committing a pending provider-command state, the provider MUST prepare
and validate a normalized serializable payload containing a schema version and
kind discriminator. Recovery MUST dispatch from the stored payload and MUST
NOT reconstruct accepted input from mutable live pool or host configuration.

#### Scenario: Pool configuration changes after acceptance
- **WHEN** provider configuration changes after fulfillment acceptance but
  before a recovery retry
- **THEN** the retry uses the original stored prepared payload

### Requirement: Deterministic provider command idempotency

Create and teardown provider commands MUST use the job service's
contract-based deduplication path with deterministic identifiers derived from
`capacity_reservation_id` or `fulfillment_id`, action kind, and command schema
version. Repeated or concurrent submission of the same logical action MUST
observe one underlying job.

#### Scenario: Recovery retries create submission
- **WHEN** a pending create command is retried after an uncertain submission
- **THEN** at most one underlying create job is enqueued and the existing job
  identity is observed

#### Scenario: Recovery retries teardown submission
- **WHEN** a pending teardown command is retried after an uncertain submission
- **THEN** at most one underlying teardown job is enqueued and the existing job
  identity is observed

### Requirement: Provisioning-owned lifecycle convergence

After `begin_fulfillment` is durably accepted, the provisioning service MUST
own provider submission, retry, provider-status convergence, output
persistence, settlement-result delivery, teardown, and final physical-resource
reclamation. Progress MUST NOT depend on storefront polling.

Pending and in-progress work MUST be recovered periodically through durable
claims that stay safe under concurrent claim attempts; on the service's SQLite
database the single writer serializes those attempts, which is not a
distributed multi-replica protocol. Database locks MUST be released before
external provider calls.

#### Scenario: Process restarts after acceptance
- **WHEN** the provisioning process restarts with a pending or in-progress
  fulfillment
- **THEN** periodic recovery resumes and converges the lifecycle without a new
  storefront command

#### Scenario: Worker dies after claiming work
- **WHEN** a worker dies after committing a claim but before completing the
  external call
- **THEN** the claim expires and another worker can safely retry the operation

### Requirement: Durable fulfillment status and result queries

The provisioning service MUST expose `get_fulfillment_status(fulfillment_id)`
and `get_fulfillment_result(fulfillment_id)` over the existing
storefront→provisioning authenticated channel. Both MUST read directly
from durably persisted fulfillment state; neither requires a separate
delivery-acknowledgement mechanism, since a read reflects current state
on demand rather than requiring retry-until-acknowledged delivery.

The provisioning service does not push `SettlementResult` to the
storefront, and this requirement's durability guarantee does not depend
on push delivery: a terminal or otherwise reportable fulfillment
transition commits atomically with the state these queries read,
regardless of whether or when it is polled.

#### Scenario: Status query after process restart
- **WHEN** `get_fulfillment_status` is called for a fulfillment whose
  provisioning process previously restarted mid-lifecycle
- **THEN** it returns the current, recovered state without requiring the
  storefront to have polled during the restart window

#### Scenario: Result query for a completed fulfillment
- **WHEN** `get_fulfillment_result` is called for a fulfillment that
  reached a terminal successful state
- **THEN** it returns the normalized result and, if applicable,
  credentials obtained fresh for this call

#### Scenario: Repeated result queries are idempotent by construction
- **WHEN** `get_fulfillment_result` is called more than once for the same
  `fulfillment_id`
- **THEN** each call independently reflects current durable state; no
  deduplication bookkeeping is required because reads have no delivery
  side effect to duplicate

### Requirement: Credentials stay with the job authority and are read on demand

Raw credentials MUST NOT be persisted in the fulfillment aggregate, its
settlement records or provider metadata, or any result row. The job
authority's records of the credentials its jobs' executors reported are the
only provisioning store that holds them. `get_fulfillment_result` MUST read
the credentials its fulfillment's create job reported from that store at the
moment it is called, only for an `active` fulfillment, and MUST return them
only in that response over the authenticated channel.

#### Scenario: Fulfillment succeeds but is never queried
- **WHEN** a fulfillment reaches a successful terminal state and
  `get_fulfillment_result` is never called
- **THEN** fulfillment remains successful and credentials remain
  obtainable on demand whenever the storefront does call, with no
  separate delivery-retry state to manage

### Requirement: Atomic abandonment and release

Transitioning an unfulfilled assigned settlement to `abandoned` and releasing
or superseding its capacity reservation MUST occur in one database
transaction. Lease lifecycle code SHOULD perform this transition directly;
periodic watchdog processing MUST reconcile missed transitions.

#### Scenario: Reservation expires before fulfillment begins
- **WHEN** an assigned reservation expires before `begin_fulfillment`
- **THEN** the assignment becomes abandoned and its held capacity is released
  atomically

### Requirement: The provisioning service answers an unroutable request by what failed to match

The provisioning service's authentication middleware MUST answer a request that resolves to
no route contract, without signing it, with 404 when no contract names its path, 405 naming
the allowed methods when a contract names its path under another method, and 400 naming the
field when its route's body resource cannot be bound. Such an answer is unsigned because no
contract supplies the operation and resource a response proof binds.

A route contract's path pattern MUST consist of literal segments, single-segment named
captures (`[^/]+`), and finite alternations of literal segments, optionally ending in an
optional trailing slash (`/?`), and building a contract from a declaration MUST refuse any
other pattern. Composing the route table MUST compare the contracts of different
contributions segment by segment, a pattern ending in an optional slash as both its forms,
and MUST refuse, before the service accepts traffic, two whose method and segments can
match one request. Within one contribution, the first matching contract MUST decide, in
the order its owner gave.

#### Scenario: An unknown path is requested

- **WHEN** a request names a path no route contract matches
- **THEN** the service answers an unsigned 404 before checking authentication

#### Scenario: A known path is requested with another method

- **WHEN** a request uses a method no contract binds to a path a contract names
- **THEN** the service answers an unsigned 405 whose `Allow` names the contract's methods

#### Scenario: A route's body resource is missing

- **WHEN** a request matches a route whose bound resource is a body field it omits
- **THEN** the service answers an unsigned 400 naming the field

#### Scenario: Two contributions claim one route

- **WHEN** the route table is composed from two contributions whose contracts, compared
  segment by segment, can both match one method and path
- **THEN** composition is refused before the service accepts traffic

#### Scenario: A contract's pattern is outside the grammar

- **WHEN** a contribution declares a route whose pattern uses a construct other than a
  literal segment, a single-segment capture, a literal alternation, or a terminal optional
  slash
- **THEN** building its contract is refused, naming the route

#### Scenario: The service's own route table composes

- **WHEN** the provisioning composition root assembles the family's routes and every
  contribution the service ships
- **THEN** every contract is built under the grammar and composition succeeds
- **AND** a path with or without a route's optional trailing slash resolves to that route

#### Scenario: One contribution orders overlapping routes

- **WHEN** one contribution declares a literal route before a capture route that would also
  match it
- **THEN** composition succeeds and a request for the literal path resolves to the literal
  route

### Requirement: The family client names an unauthenticated answer

The compute provisioning client MUST report an answer that carries no response
authentication as unauthenticated, with its status, distinctly from one whose
authentication is malformed or from another principal. It MUST still refuse the answer,
and the report MUST contain no part of the response body, no header value, and no
credential.

#### Scenario: The client and service route tables differ

- **WHEN** the client sends a request the service's table does not route and receives an
  unsigned 405
- **THEN** the client refuses it and reports an unauthenticated 405

### Requirement: An operator-named VM guest satisfies provisioning's naming rules

VM's operator route that creates a VM by name MUST refuse, with 422 and before anything is
prepared, a guest name that is not a valid hostname label or whose login, stripped to
letters and digits, is not at most 32 characters starting with a letter.

#### Scenario: An operator names a guest whose login is too long

- **WHEN** an operator creates a VM named so that its login exceeds 32 characters
- **THEN** the request is refused with 422 naming the rule, and no job is submitted

### Requirement: VM hosts must provide hardware virtualization

Host preparation MUST fail, naming the cause, on a host whose CPU exposes no hardware virtualization extension or that has no KVM device once the KVM modules are loaded. VM creation MUST request KVM explicitly, so a VM is never created under software emulation on a host that has lost KVM since it was prepared.

#### Scenario: A host without virtualization extensions

- **WHEN** host preparation runs on a machine whose CPU exposes neither `vmx` nor `svm`, such as a cloud instance created without nested virtualization
- **THEN** preparation fails before configuring KVM networking or rebooting, with a message saying hardware virtualization is unavailable

#### Scenario: KVM disappears after preparation

- **WHEN** a create job runs on a prepared host whose KVM device is no longer present
- **THEN** the create fails reporting that KVM is unavailable, and no VM is left running under emulation

### Requirement: Host preparation defaults to the image VM creation uses

Host preparation MUST default to preparing a host for the image source VM creation defaults to, so a host prepared without options can serve the VMs market fulfillment creates. Preparing for a golden image MUST be an explicit choice.

#### Scenario: A host is prepared without options

- **WHEN** an operator runs host preparation without naming an image setup type
- **THEN** the host is prepared for scratch-image VMs, and no object-storage, service-account, or image-build step runs

#### Scenario: The operator names the golden image

- **WHEN** an operator runs host preparation naming the golden image setup type
- **THEN** the golden-image steps run as before

### Requirement: Intended lease ends are reported separately from capacity release

Compute provisioning MUST deliver each `site.lease_ended` event's signed report to the owning storefront through a consumer of the eventing system, keyed by event identity, the report signed with the site's service identity in the transaction that records the event and kept in a table of its own, retained under its own setting, unlimited by default, and never pruned while its event is retained. The consumer MUST hold one destination per configured storefront peer: a destination is parked when its peer answers unsupported, until an administrator resumes it, and on resume receives the reports it missed whose events are still retained; a peer configured beside or in place of another is a new destination that receives no event recorded before it, a first peer receives what was recorded since the consumer's last read, and a peer no longer configured has its destination retired, its undelivered reports, those its consumer had not yet read included, going to the finally sink. A report no longer kept is abandoned to the finally sink rather than retried. Compute provisioning MUST keep acknowledgements separate from the capacity-released callback and expose the same signed report through the authenticated lease read for recovery. A report pending or parked when the service is upgraded MUST be delivered, or stay parked, after it under its original identity. The report MUST state intended end, not prove teardown or free capacity ([`adversarial-design.md`, "Intent and outcome are separate records"](../../../docs/guidance/engineering/adversarial-design.md#intent-and-outcome-are-separate-records); [`adversarial-design.md`, "A signed record is its signer's claim"](../../../docs/guidance/engineering/adversarial-design.md#a-signed-record-is-its-signers-claim)).

#### Scenario: The site crashes after recording an end

- **WHEN** the end transition commits and the process crashes before sending its report
- **THEN** recovery delivers the stored event with its original identity, instant and cause, rather than rebuilding them from the reservation's later state

#### Scenario: An acknowledgement is lost

- **WHEN** the storefront receives a report but its acknowledgement is lost
- **THEN** the consumer retries the same event identity and payload until acknowledged

#### Scenario: An older receiver is unsupported

- **WHEN** the owning storefront responds 404 or explicitly unsupported to a report push
- **THEN** the consumer parks that peer's destination and the signed report stays readable for authenticated pull recovery; transient failures instead retry

#### Scenario: The owning storefront's peer is reconfigured

- **WHEN** an operator configures another storefront peer while reports for the previous peer are pending, or recorded and not yet read by the consumer
- **THEN** none of those reports is sent to the new peer, and the previous peer's destination is retired, its pending reports written to the finally sink and still readable through the authenticated lease read

#### Scenario: A pending report outlives its retention

- **WHEN** an operator sets a finite report retention and a report's delivery is still pending past it, its peer down
- **THEN** the report is kept while its event is, and delivered when the peer returns

#### Scenario: A report is pending at upgrade

- **WHEN** a deployment holding an undelivered or parked lease-end report is upgraded
- **THEN** after the upgrade the report is delivered, or stays parked, under its original event identity and signed payload

#### Scenario: Teardown completes after the report

- **WHEN** the site reports an intended end and physical teardown completes later
- **THEN** the separate capacity-released callback retains its own acknowledgement and is still the signal of proven capacity return

#### Scenario: The storefront recovers by reading the lease

- **WHEN** a storefront misses a pushed report and reads the lease
- **THEN** the authenticated response contains the original report's payload and site proof for verbatim retention and return to the buyer

### Requirement: Site end reporting is mechanism neutral

The site MUST report lease ends only to the owning storefront and MUST NOT require a payment transaction ID, payment-mechanism dependency or payee credential to record or deliver them.

#### Scenario: A lease ends under either settlement mechanism

- **WHEN** a VM or bare-metal lease ends regardless of its deal's settlement mechanism
- **THEN** the same site event and delivery path apply without a call to any payment authority

### Requirement: A bare-metal reclaim tolerates an account its grant never created

A bare-metal reclaim MUST succeed, reporting the tenant account absent, when the tenant
account it names does not exist on the host under an existing reclaim policy, and MUST NOT
create the account. Where the account exists it MUST remove the lease's key, or lock or
delete the account, as its policy says. Under bounded working-data cleanup, account
absence alone MUST NOT establish success: protected reservation attribution and verified
absence of all covered data, IPC and activity are required.

#### Scenario: A grant failed before creating its account

- **WHEN** a compensating teardown under an existing reclaim policy reclaims access for a grant whose tenant account was never created
- **THEN** the reclaim succeeds reporting the account absent, and no account is created

#### Scenario: A grant created its account and installed its key

- **WHEN** a reclaim under the default policy runs for an account holding the lease's key
- **THEN** that key is removed and the account is otherwise unchanged

#### Scenario: A bounded grant failed before creating its account

- **WHEN** bounded reclaim has its protected reservation receipt and finds no account
- **THEN** it succeeds only after verifying absence of the receipt's covered data, IPC and activity without creating an account

### Requirement: A bare-metal reclaim's printed fact is a diagnostic

A bare-metal reclaim's fact MUST be read through the compute family's fact reader
for the reclaim's action, and checked against the job as a grant's is: its action,
execution host, tenant account, the physical machine when the job names one, and
success. A fact that matches MUST be the reclaim's result unchanged. A fact that
does not match MUST NOT be recorded as the result; the result MUST name only the
mismatch. With no fact read, the reclaim carries no result.

The result is diagnostic. Whether the teardown succeeded or failed MUST be decided
by the reclaim job's status alone, as for any teardown, and the reclaim's result
MUST NOT add an evidence or linkage condition to the teardown or to the release
that follows it.

#### Scenario: A reclaim's fact matches its job

- **WHEN** a reclaim succeeds and its printed fact names the job's action, host,
  tenant account, and machine, and reports success
- **THEN** the reclaim's result is that fact

#### Scenario: A reclaim's fact names another tenant

- **WHEN** a reclaim job succeeds and its printed fact names a tenant account
  other than the job's
- **THEN** the reclaim's result names only the mismatch, and the teardown is
  judged by the job's success as any teardown is

#### Scenario: A reclaim prints no fact

- **WHEN** a reclaim job's output carries no fact for the reclaim's action
- **THEN** the job carries no result, and the teardown is judged by the job's status

### Requirement: A VM teardown removes only what its guest created

A VM teardown MUST remove only artifacts attributable to its own guest: its libvirt
domain and that domain's storage and firmware variables, its cloud-init image, its relay
proxy, its DHCP reservation, and the firewall and NAT rules created for it. Every rule a
VM create adds for a guest MUST carry a marker naming that guest, and teardown MUST
remove rules by that exact marker; a rule created without the marker MUST be matched by
the guest's exact address, never by a prefix of it. A rule shared by every guest MUST NOT
be removed by one guest's teardown.

A teardown that finds no cleanup record for its guest MUST NOT treat the guest as absent
on that ground: it MUST look for each artifact attributable to the guest by name, remove
each one it finds, and report the guest absent only when it finds none. An artifact it
cannot attribute to the guest MUST fail the teardown, naming the artifact, so the
fulfillment's teardown fails visibly and its capacity stays held.

A guest's relay proxy is removed only once the host's running VM tunnel client has
reloaded without it: until then the client may still hold the proxy's relay port. A
teardown whose reload fails MUST fail, so the reservation's capacity and its relay port
lease stay held, and a later teardown of the same guest MUST reload the client before it
succeeds or reports the guest absent, even when the proxy's configuration entry is
already gone. Every action that removes a guest's relay proxy, an operator's undefine
included, MUST fail when that reload fails, and MUST leave the reload owed to the
guest's next teardown.

A teardown MUST fail, keeping its cleanup record for a retry, when the host refuses the
removal of one of its guest's artifacts, a running domain's stop included, or when the
state that would show an artifact gone cannot be read. An artifact already absent MUST
NOT fail it, so a retry after a partial teardown removes what remains and succeeds.

#### Scenario: Two guests' addresses share a prefix

- **GIVEN** two guests on one host whose addresses are `192.0.2.1` and `192.0.2.12`
- **WHEN** the first guest is torn down
- **THEN** only its rules are removed, and the second guest's rules remain

#### Scenario: A create failed before writing its cleanup record

- **WHEN** a VM teardown runs for a guest whose create left a domain and disk image but no cleanup record
- **THEN** the domain and its storage are removed by the guest's name, and the teardown succeeds

#### Scenario: Nothing of the guest remains

- **WHEN** a VM teardown runs for a guest with no cleanup record and no domain, image, proxy, reservation, or marked rule on the host
- **THEN** it succeeds, reporting the guest absent

#### Scenario: An artifact cannot be attributed

- **WHEN** a VM teardown with no cleanup record finds a rule it cannot attribute to the guest
- **THEN** the teardown fails naming that rule, and the reservation's capacity stays held

#### Scenario: The tunnel client does not apply a proxy's removal

- **WHEN** a VM teardown removes its guest's proxy from the VM tunnel client's configuration and the client's reload fails
- **THEN** the teardown fails, and the reservation's capacity and relay port lease stay held
- **AND** a retry reloads the client before it succeeds, though the configuration no longer names the guest

#### Scenario: The host refuses a removal

- **WHEN** a VM teardown with a cleanup record finds its guest's domain defined and the host refuses to undefine it
- **THEN** the teardown fails, the cleanup record stays, and the reservation's capacity stays held
- **AND** a retry undefines the domain, removes its storage, and succeeds

### Requirement: A VM guest is created from a pinned, verified image

A VM create from scratch MUST use one dated release of its cloud image, named by that
release's URL and the SHA-256 its published checksum list gives, never a moving latest
path. It MUST verify the image's SHA-256 before the image backs any disk, whether it
downloaded the image or found it already on the host, and an image that fails
verification MUST fail the create before any disk or domain is defined, without being
used. Only an `x86_64` image is pinned: a create whose target host reports another
machine architecture MUST fail, naming it, before any host effect.

#### Scenario: A create downloads its pinned image

- **WHEN** a VM create from scratch runs on an `x86_64` host that holds no copy of the pinned image
- **THEN** it downloads the pinned release, verifies its SHA-256, and only then creates the guest's disk from it

#### Scenario: A downloaded image does not match its checksum

- **WHEN** the image a create downloads does not match its pinned checksum
- **THEN** the create fails before defining a disk or a domain, and the image is not used

#### Scenario: An image already on the host does not match its checksum

- **WHEN** a create finds a file at the pinned image's path whose SHA-256 is not the pinned one
- **THEN** the create fails before defining a disk or a domain, and the file is not used

#### Scenario: The host is not x86-64

- **WHEN** a VM create from scratch targets a host whose machine architecture is not `x86_64`
- **THEN** the create fails naming the architecture, before any host effect

### Requirement: A host's boot GPU is passed through only by an operator's opt-in

A VM create selecting a GPU for passthrough, whether as its first choice, as an
alternative after a failed attempt, or among several for a multi-GPU guest, MUST decide
whether a candidate is the host's boot GPU, the device the host's console runs on, from
that candidate's own kernel boot flag, and MUST NOT select the boot GPU unless the pool's operator-owned
provider configuration sets `vm_passthrough_boot_gpu` true. No job parameter, buyer
term, or storefront request MUST be able to set it. With it set, the boot GPU MUST be
eligible only when, at the moment of selection, the host's GPU capability inventory
lists it as available for passthrough, the kernel reports it bound to the passthrough
driver, and no defined guest has it attached; the inventory alone MUST NOT make it
eligible. The create MUST NOT bind or unbind a device. Every part of the create that
excludes or refuses the boot GPU MUST use the same test and the same setting, and a
create left with no eligible GPU MUST fail before defining a domain.

#### Scenario: A host's only GPU is its boot GPU and the pool does not opt in

- **WHEN** a GPU VM create runs on a host whose only GPU is its boot GPU, in a pool that does not set `vm_passthrough_boot_gpu`, whatever the capability inventory lists
- **THEN** no GPU is selected, and the create fails before defining a domain

#### Scenario: The boot GPU is listed first in the host's device listing

- **WHEN** the host's device listing prints each device's slot before its class, and the boot GPU is among the inventory's available devices, in a pool that does not opt in
- **THEN** the boot GPU is still recognized by its own boot flag and is not selected

#### Scenario: The pool opts in and the boot GPU is prepared

- **WHEN** the pool sets `vm_passthrough_boot_gpu` true, the inventory lists the boot GPU as available, the kernel reports it bound to the passthrough driver, and no guest has it attached
- **THEN** the create selects the boot GPU and passes it through

#### Scenario: The inventory is stale

- **WHEN** the pool sets `vm_passthrough_boot_gpu` true and the inventory lists the boot GPU as available, but the kernel reports it bound to its host driver, or to no driver
- **THEN** the boot GPU is not selected, and a create with no other eligible GPU fails before defining a domain

#### Scenario: The pool opts in but another guest holds the boot GPU

- **WHEN** the pool sets `vm_passthrough_boot_gpu` true, but a defined guest has the boot GPU attached
- **THEN** the boot GPU is not selected

#### Scenario: A create retries after its first GPU fails

- **WHEN** a GPU VM create's first GPU fails to attach, the only other GPU the inventory lists is the boot GPU, and the pool does not opt in
- **THEN** the boot GPU is not tried, and the create fails having no other eligible GPU

### Requirement: A GPU guest's readiness wait and autostart are set by its pool's operator

A GPU VM create MUST wait for its guest to confirm setup for at most
`vm_setup_wait_attempts` attempts, `vm_setup_wait_interval_seconds` apart, defaulting
to 10 and 30, and MUST fail, naming that bound, when the wait runs out; it MUST NOT
report a guest ready that has not confirmed its setup. Each setting MUST be a positive
integer, and a value that is not MUST fail the create before any host effect. A
created guest MUST be set to start on host boot unless `vm_autostart` is false; absent,
it is true. These settings MUST come only from the pool's operator-owned provider
configuration, never from a job parameter, a buyer term, or a storefront request, and
none of them changes what teardown removes.

#### Scenario: A pool states no readiness or autostart setting

- **WHEN** a GPU VM create runs in a pool whose provider configuration sets none of these
- **THEN** it waits at most ten attempts thirty seconds apart, and sets the guest to start on host boot, as before

#### Scenario: A pool extends the readiness wait

- **WHEN** the pool sets `vm_setup_wait_attempts` to 40 and `vm_setup_wait_interval_seconds` to 15
- **THEN** the create waits at most forty attempts fifteen seconds apart, and fails naming that bound if setup is not confirmed within it

#### Scenario: A setting is not a positive integer

- **WHEN** the pool sets `vm_setup_wait_attempts` to `0`, a negative number, or text
- **THEN** the create fails naming the setting, before any host effect

#### Scenario: A pool turns autostart off

- **WHEN** the pool sets `vm_autostart` to false
- **THEN** the created guest is not set to start on host boot, and its teardown removes the same artifacts as any guest's

### Requirement: Provider variables preserve relay role authority

Provider extra variables MUST NOT replace the accepted proxy action, exact proxy
identity, local or remote target, or runtime client and helper selection. VM
preparation and execution MUST reject these names even when a direct job emits
no relay input, and execution MUST recheck stored provider variables. Bare-metal
preparation and execution MUST continue refusing undeclared provider variables.
Operator inventory and host-preparation configuration remain available outside
provider extras; raw operator Ansible invocation retains Ansible's precedence.

#### Scenario: A provider attempts to redirect a proxy

- **WHEN** provider extras name a proxy operation, identity, endpoint, or runtime client control
- **THEN** preparation rejects acceptance and stored malicious extras are refused before Ansible execution

#### Scenario: A direct job receives relay inputs through provider extras

- **WHEN** provider extras attempt to introduce a relay target or cleanup operation into a direct job
- **THEN** the extras are refused rather than changing the accepted access mode

### Requirement: Relay machinery belongs to the compute family

Relays, their port leases, allocation, release, reconciliation, administration, definition import, rebinding refusals, grant signing, and execution-time resolution MUST be owned by the compute family kit, not by any one domain, and every domain whose deliveries a relay carries MUST use that one implementation. A pool's relay reference MUST be stored once for every provider. Every provider whose deliveries may use a relay MUST accept the reference as `provider_config.relay_id` and write it through the family's reference, so that the rebinding rule applies to every pool alike. The provisioning service MUST register the release effect, the reconciliation worker, and the relay definitions document once, for every domain.

#### Scenario: A bare-metal pool references a relay

- **WHEN** an operator writes a bare-metal pool with `provider_config.relay_id` naming a relay
- **THEN** the reference is recorded where a VM pool's is, and the same rebinding rule governs it

#### Scenario: A pool names a relay that does not exist

- **WHEN** a pool of either provider is written with a `relay_id` no relay has
- **THEN** the write is rejected naming the relay, and no reference is recorded

#### Scenario: VM and bare-metal deliveries share a relay

- **WHEN** a VM pool and a bare-metal pool reference one relay and each allocates a port
- **THEN** both allocations come from the relay's one window through one allocator, and never collide

### Requirement: A bare-metal grant on a relay-backed pool delivers a leased port

A bare-metal grant on a pool referencing a relay MUST lease a port from the relay's window, add one proxy from the host's `127.0.0.1:22` to that port in the host's buyer-facing tunnel client, and deliver the relay's address, the leased port, and the tenant account. A reclaim MUST remove that proxy, and the port MUST be released with the reservation's capacity. Neither MUST read, write, or restart the host's management tunnel client. A bare-metal grant on a pool with no relay MUST deliver the host's buyer route as it does without relays: its `public_host` and `public_port`, each falling back to its connection's own.

#### Scenario: A relayed grant succeeds

- **WHEN** a grant runs for a bare-metal host whose pool references a relay
- **THEN** the delivered access is `ssh -p <leased port> <tenant>@<relay address>`, and the proxy is registered with the relay

#### Scenario: A relayed lease is reclaimed

- **WHEN** the reclaim for that grant succeeds and the lease's capacity is released
- **THEN** the proxy is gone from the host's buyer-facing client, the delivered access no longer connects, and the port's lease is released

### Requirement: Every relay proxy carries a signed grant

Every proxy the buyer-facing tunnel client registers MUST carry, in its own metadata, a grant the provisioning service signed with the relay's active grant-signing key, conforming to the grant specification the relay admission plugin publishes: an EdDSA JWT of type `frp-grant+jwt` whose key identifier is the signing key's RFC 7638 thumbprint, naming the relay as its audience, the leased port, an expiry no earlier than the lease's scheduled end plus a grace period, as a JSON integer of seconds equal to the grant expiry recorded on the lease, the host as its subject when the lease records one, and the lease's owning reservation as its identifier, the subject and identifier each a string, with a header of exactly `alg`, `kid`, and `typ`, and its header and claims serialized as RFC 8785 JSON. The grant MUST NOT carry an issued-at or not-before time, which a relay whose clock lags the service's would refuse. The grant MUST be signed immediately before the job's variables are written, on every attempt of the job, and MUST NOT be written into an accepted operation's persisted parameters. Neither the grant, the relay's admission token, nor the buyer-facing client's admin password MUST appear in a job read, its logs, its error, or its result: every playbook task that renders, writes, sends, or reads one of them MUST set `no_log`, and every codec whose jobs carry them MUST name their variables among the secret fields the executor redacts. The lease MUST record the grant's expiry and the identifier of the key that signed its latest grant.

#### Scenario: A relayed create is executed

- **WHEN** a create or grant job runs for a delivery holding a relay port lease
- **THEN** its proxy carries a grant for exactly that relay and port, signed with the relay's active key, and the job's persisted parameters carry no grant

#### Scenario: A relayed job's lease records no host

- **WHEN** a grant is signed for a lease that records no host
- **THEN** the grant carries no subject, its identifier is the lease's owning reservation as a string, and its expiry is an integer

#### Scenario: A port is leased again after quarantine

- **WHEN** a released port is leased to another reservation and a grant is signed for it
- **THEN** the grant's identifier is the new reservation, not the one the port's previous grant named

#### Scenario: The signer is checked against the plugin's vector

- **WHEN** the family signer signs each signing case of the plugin's published test vector with the case's key, header, and claims, and derives the key identifier of its thumbprint case
- **THEN** it produces exactly each case's token and identifier

#### Scenario: A key is rotated between acceptance and execution

- **WHEN** a relay's grant key is activated after a job is accepted and before it executes
- **THEN** the job's grant is signed with the newly active key

#### Scenario: A relayed job succeeds

- **WHEN** a relayed create or grant job succeeds and its job is read
- **THEN** the read's logs and result contain neither the grant, the relay token, nor the host's admin password

#### Scenario: A relayed job fails after writing its proxy

- **WHEN** a relayed create or grant job fails after its proxy block is written, and its job is read
- **THEN** the read's logs and error contain neither the grant, the relay token, nor the host's admin password

### Requirement: Each relay holds its own grant-signing key

Each relay MUST hold its own Ed25519 grant-signing private key, encrypted at rest under the deployment's configured encryption key. A relay definition entry MUST name the secrets-profile key holding it, read only when the relay is created; a relay created through the API with no key MUST be given one the service generates. A profile key's value MUST be the single-line standard base64 of an Ed25519 key's PKCS#8 DER, read after stripping surrounding whitespace; a value that is not MUST fail the import before any relay is created, naming the relay and the profile key and not disclosing the value. A key's identifier MUST be its RFC 7638 JWK thumbprint, the identifier the admission plugin derives from the public key. No read path MUST return a private key: relay reads MUST return the active key's identifier and public half, any staged key's, and each retired key's identifier with the time its grants remain valid until, each public half as the single-line base64 of its DER SubjectPublicKeyInfo, the form the plugin's configuration takes. Rotation MUST be two explicit operations: staging takes a private key supplied in the request, in the profile's form and under the same checks, or generates one when none is supplied, and returns its public half without signing with it; activating makes the staged key sign every later grant. A supplied private key MUST NOT appear in an access log, an error body, or the response. A retired key's grants MUST be reported valid until the latest grant expiry among the relay's unreleased leases allocated before, or in the same second as, the key's retirement, since a lease whose job was retried across a rotation may hold grants signed by more than one key, and whole-second times cannot tell a lease allocated just before the retirement from one just after it.

#### Scenario: A relay is read

- **WHEN** a relay is retrieved through the API
- **THEN** the response carries its active key's thumbprint and its public key as base64 SubjectPublicKeyInfo, and no private key material

#### Scenario: A key is staged

- **WHEN** an operator stages a new grant key for a relay
- **THEN** the service returns the new public key, and grants continue to be signed with the active key until the staged one is activated

#### Scenario: A job is retried across a rotation

- **WHEN** a job's attempt installs a grant signed with key A, key B is then activated, and a retry of the job signs its grant with B
- **THEN** the relay read reports A's grants valid until that lease is released or its grant expires, whichever is first

#### Scenario: A lease is allocated in the second its key is retired

- **WHEN** a lease is allocated in the same second as key A's retirement
- **THEN** the relay read reports A's grants valid at least until that lease's grant expiry while the lease is unreleased, and a lease allocated a second later does not extend it

#### Scenario: A definition entry names a malformed grant key

- **WHEN** the profile key a relay definition entry names holds a value that is not base64 PKCS#8 DER of an Ed25519 key, apart from surrounding whitespace
- **THEN** the import fails naming the relay and the profile key, without the value, and no relay is created

#### Scenario: A supplied key is staged

- **WHEN** an operator stages a private key supplied in the request
- **THEN** the response carries that key's public half and thumbprint, and neither the response, an error body, nor an access log carries the private key

#### Scenario: A definition entry names no grant key

- **WHEN** a relay definition entry names no grant-key profile key
- **THEN** the import fails naming the entry, and no relay is created without a key

### Requirement: A relay without an active grant key is refused before dispatch

Fulfillment preparation MUST refuse a pool whose referenced relay holds no active grant-signing key, naming the relay and what is missing, as it refuses a relay with no admission token. A relay serving buyer access MUST run the admission plugin configured with an issuer for the relay — its audience, a port range containing the relay's window, and the relay's public keys; that is the operator's installation, which the service does not observe or verify. The operator's runbook check, an ungranted proxy refused by the deployed relay, is the evidence that a relay enforces admission, run before a relay-backed pool first serves buyers and after any change to the relay's plugin configuration.

#### Scenario: A relay has no active key

- **WHEN** a fulfillment is requested against a pool whose relay holds no active grant key
- **THEN** the request is rejected before dispatch, naming the relay and the missing key

### Requirement: A host's management route does not use its pool's buyer relay

A write MUST NOT leave a host in a relay-backed pool with a connection address equal to that relay's address: a host MUST NOT be placed in such a pool, by registration, inventory import, a host definitions document, or a move; a placed host's connection MUST NOT be changed, by an update, an inventory import, or a host definitions document, to its pool's relay's address; a pool MUST NOT be pointed at a relay whose address is the connection address of a host the pool holds; and a relay's address MUST NOT be set to the connection address of a host placed in a pool referencing it. Each refusal MUST leave every row the write named as it was. Management proxies carry no grant, and a relay enforcing admission would refuse them; admitting them by a static list would let a token holder bind a dropped host's management port. The comparison is of normalized addresses and does not detect aliases.

#### Scenario: A host reached through the buyer relay is placed

- **WHEN** an operator places a host whose connection address is the address of the relay its new pool references
- **THEN** the placement is refused, naming the host and the relay

#### Scenario: A placed host's connection is moved onto its pool's relay

- **WHEN** an operator updates, or imports, the connection of a host placed in a relay-backed pool to that relay's address
- **THEN** the write is refused, naming the host and the relay, and the host keeps its previous connection

#### Scenario: A pool is pointed at the relay one of its hosts is managed through

- **WHEN** an operator sets a pool's relay reference to a relay whose address is the connection address of a host the pool holds
- **THEN** the write is refused, naming the host and the relay, and the pool keeps its previous relay reference

### Requirement: Relay holdings are readable by the administrator

The provisioning service MUST serve, to the administrator only, the leases a relay holds: for each, its port, host, owning reservation, release time if released, grant expiry, and signing key identifier. It MUST NOT return any credential.

#### Scenario: A torn-down delivery's port is read

- **WHEN** the administrator reads a relay's holdings after a delivery on it was torn down and its capacity released
- **THEN** that delivery's lease is shown released with its grant's expiry, and no other lease holds its port

### Requirement: The buyer-facing tunnel client is hardened on every host

Host preparation for a VM host and for a bare-metal host MUST install the buyer-facing tunnel client from one shared family role, with its configuration readable only by root, and its admin API bound to a loopback port below 1024 and protected by a password generated for that host at preparation. Every task that reloads the client or reads its status MUST authenticate with that password. The client's configuration belongs to the host, which is sold either as VM slices or as a whole host, never both at once. Adding or removing a proxy MUST reload the client and MUST NOT restart it; the client MUST be restarted only when its relay baseline or its service unit changes, as when its pinned frp version changes.

#### Scenario: An unauthenticated call reaches the admin API

- **WHEN** a process on the host calls the client's admin API without the host's admin password
- **THEN** the call is refused, and neither the configuration nor the relay token is disclosed

#### Scenario: A bare-metal host is prepared for relay access

- **WHEN** bare-metal host preparation runs with a relay address and admission token
- **THEN** the host runs the buyer-facing client from the same role a VM host uses, with the same protections

### Requirement: Hosts and relays run frp from one verified pin

The buyer-facing tunnel client and a relay's frps MUST be installed from one pinned frp version, the version the admission plugin is tested against, from a release archive whose SHA-256 is pinned beside the version and checked before anything is extracted. Each binary MUST be installed at a path naming its version, and an install MUST be skipped only when that path exists, so that a changed version is installed and a binary placed elsewhere, such as a management client's, is never run in its place or replaced. A version or platform with no pinned digest MUST be refused. The pin MUST equal the version and digest the admission plugin's pins file records.

#### Scenario: A host already holds an frp client binary

- **WHEN** buyer-facing client preparation runs on a host whose management client installed an frp binary at the common path
- **THEN** the pinned archive is downloaded, verified, and installed at its versioned path, the buyer-facing client runs that binary, and the management client's binary is untouched

#### Scenario: A downloaded archive does not match its pin

- **WHEN** the archive's SHA-256 differs from the pinned digest
- **THEN** the install fails and no binary is installed

### Requirement: A relay prepared by the family role runs admission and discloses no secret

Relay preparation MUST install frps with the admission plugin as a plain program from a wheel and hash-pinned requirements it is given, MUST refuse to run without a relay admission token supplied to it, and MUST NOT print, write outside the relay, or return the token or any other credential. It MUST check the plugin's configuration with the plugin before installing it, MUST reload the plugin on a configuration change without restarting frps, and MUST configure frps to consult the plugin for every new proxy.

#### Scenario: Relay preparation runs

- **WHEN** relay preparation runs with a token, the plugin's wheel and requirements, and a valid plugin configuration
- **THEN** frps consults the plugin on `NewProxy`, the plugin runs from the given wheel, and the run's output and the controller's disk carry no token

#### Scenario: An invalid plugin configuration is supplied

- **WHEN** relay preparation is given a plugin configuration the plugin does not load
- **THEN** preparation fails before replacing the running configuration

### Requirement: A bare-metal reclaim ends the tenant's activity

Where the tenant account exists, every reclaim policy MUST, after removing the lease's key, end the account's sessions and lingering, kill its remaining processes, and remove its cron and `at` jobs, before keeping, locking, or deleting the account. A lock or delete that fails, or a process of the account still running afterwards, MUST fail the reclaim rather than be reported as success. The reclaim's fact MUST report what was ended, and remains diagnostic.

#### Scenario: The tenant left a process running

- **WHEN** a reclaim runs for an account with a process still running and a crontab entry
- **THEN** the process is killed, the crontab entry removed, and the reclaim succeeds only once neither remains

#### Scenario: A delete fails

- **WHEN** a reclaim under the `delete_user` policy cannot delete the account
- **THEN** the reclaim fails, and the teardown is not recorded as complete

### Requirement: A relayed create reports its relay under one block

Every variant of a VM create's printed fact MUST report relay access under a block named `relay`, and the VM codec MUST read a relayed create's delivery evidence from that block.

#### Scenario: A relayed create without a buyer key

- **WHEN** a relayed create prints its generated-key variant of the fact
- **THEN** its relay block is read like the buyer-key variant's, and delivery evidence names the relay's address and the leased port

### Requirement: Bounded working-data cleanup is an explicit bare-metal policy

The selected-site operator SHALL explicitly select bounded working-data cleanup before granting a temporary nonroot account. The policy SHALL remove the account, its home, attributable UID-owned shared scratch and tenant IPC within protected configured boundaries. Requests SHALL NOT select deletion targets or privileged identities. Existing reclaim policies SHALL retain their data semantics.

#### Scenario: A request supplies a cleanup target

- **WHEN** a buyer or job request attempts to override the protected cleanup roots, home, UID or policy
- **THEN** bounded grant or cleanup refuses before any destructive effect

#### Scenario: An existing policy is used

- **WHEN** a host uses key removal, account locking or ordinary account deletion
- **THEN** bounded working-data removal is not implicitly enabled

### Requirement: Tenant UIDs remain consumed for the policy lifetime

A bounded grant SHALL durably consume a fresh local UID and same-number private primary GID before group/account creation, bound to its reservation and tenant account. Equivalent retries SHALL reuse that identity; another reservation SHALL never reuse it, including after failure or completed cleanup. Allocation SHALL exclude root, system, operator, service and conflicting NSS user/group identities, and SHALL fail closed on exhaustion or invalid history.

#### Scenario: Creation fails after UID consumption

- **WHEN** account creation fails after its UID was recorded
- **THEN** a retry of that reservation uses the same UID and another reservation consumes a different UID

#### Scenario: Cleanup completed and another tenant arrives

- **WHEN** a new reservation requests access after a prior reservation completed cleanup
- **THEN** it receives a UID not consumed by any prior reservation in the policy lifetime

#### Scenario: A private group identifier conflicts

- **WHEN** an otherwise eligible numeric UID has an NSS group or consumed GID collision
- **THEN** allocation excludes that UID/GID pair before either account or group creation

#### Scenario: Concurrent reservations allocate

- **WHEN** independent helper processes allocate concurrently
- **THEN** durable serialization prevents duplicate UID issuance

#### Scenario: An account already exists without a receipt

- **WHEN** bounded grant finds an existing account with no matching protected reservation receipt
- **THEN** it refuses without adopting or modifying that account

#### Scenario: Established ledger state is missing or invalid

- **WHEN** normal operations find established consumption history missing, corrupt or mismatched
- **THEN** no new bounded grant or cleanup proceeds, no history is initialized from current NSS state, and the host stays unavailable pending operator recovery

#### Scenario: Service state is restored or redeployed

- **WHEN** the operator restores a service database, redeploys its image or resets a campaign
- **THEN** the protected host consumption ledger is preserved independently and unchanged

#### Scenario: Valid older host history may have been restored

- **WHEN** the operator knows or suspects that a structurally valid older host ledger was restored
- **THEN** the operator keeps the host unavailable until complete consumption history is verified or the host is decommissioned
- **AND** the host-local ledger does not claim to detect its own valid rollback

### Requirement: Cleanup targets are protected and bounded

Bounded cleanup SHALL derive targets from protected host policy and reservation receipts. It SHALL NOT traverse symlinks, cross unexpected mounts, delete root/operator/service targets, or recursively remove foreign-owned descendants. Unreadable state, policy drift, identity mismatch or unsafe topology SHALL fail cleanup. Other owners' non-selected shared-root entries SHALL remain intact.

#### Scenario: A tenant symlink points outside a covered root

- **WHEN** cleanup finds a tenant-owned symlink to an operator file
- **THEN** it may remove the link itself and leaves the target untouched

#### Scenario: A candidate directory contains foreign data

- **WHEN** a selected tenant directory contains a descendant owned by another UID
- **THEN** cleanup refuses recursive removal and reports failure without deleting that foreign entry

#### Scenario: A covered root contains a bind mount

- **WHEN** traversal encounters a mount not authorized by protected policy
- **THEN** cleanup refuses rather than traversing it

#### Scenario: A containing directory permits foreign replacement

- **WHEN** a selected entry lies beneath a foreign-owned directory, even one currently read-only, or beneath a nonsticky directory with effective group/other write authority including an ACL mask
- **THEN** cleanup refuses the entire candidate preflight before deleting any candidate and does not record completion
- **AND** root-owned sticky shared roots remain supported when foreign UIDs cannot replace the selected root/tenant-owned entries

### Requirement: Tenant IPC cleanup requires unambiguous ownership

Bounded cleanup SHALL remove attributable path-backed IPC within protected roots and System V shared memory, semaphores and message queues whose owner and creator both match the recorded UID. An object with only one matching identity SHALL cause refusal. Unavailable inventories or unsupported kernel interfaces SHALL fail cleanup; completion SHALL require verified absence of covered tenant IPC.

#### Scenario: System V ownership differs from creation

- **WHEN** an IPC object's owner matches the tenant but its creator does not, or the reverse
- **THEN** cleanup fails without deleting that object

#### Scenario: A tenant account is gone but IPC survives

- **WHEN** the protected receipt identifies a UID whose account is absent and whose covered IPC remains
- **THEN** cleanup removes only unambiguously attributable IPC and verifies absence before completing

### Requirement: Bounded cleanup checks quiescence without owning termination

Bounded cleanup SHALL independently verify no process references the recorded UID after the access role verifies termination of sessions, lingering and scheduled activity. It SHALL NOT implement or duplicate those termination barriers or trust a caller’s assertion of quiescence. New execution SHALL remain excluded through cleanup; unreadable process state or a surviving UID process SHALL fail cleanup.

#### Scenario: A process retains the UID after account deletion

- **WHEN** an account is absent but a process still references its recorded UID
- **THEN** bounded cleanup fails and the host's capacity remains held

#### Scenario: A grant arrives after cleanup started

- **WHEN** a grant for a reservation runs after reclaim cleaned that reservation's receipt and before completion
- **THEN** the helper refuses the grant and no account, private group or SSH key is restored
- **AND** reclaim's cleanup retries remain available

### Requirement: Bounded cleanup completes only after verified absence

Bounded reclaim SHALL succeed only after verifying account, recorded private primary group, home, attributable covered scratch and IPC absence and committing a protected completion receipt. Retries SHALL resume safely after partial deletion, including an absent account, without recreating it or releasing consumed UIDs. Missing attribution SHALL fail closed. Receipt contents SHALL remain diagnostic; helper or role failure SHALL fail the reclaim job and retain capacity through ordinary lease release.

#### Scenario: Account deletion succeeds before a crash

- **WHEN** reclaim retries after the account was removed but before completion was recorded
- **THEN** it uses the protected UID receipt to remove remaining covered data and verifies every covered absence before success

#### Scenario: A reserved account was never created

- **WHEN** reclaim finds a valid reservation receipt but no account ever created for it
- **THEN** it verifies the covered UID, home, scratch, IPC and activity absent and completes without creating an account

#### Scenario: An absence claim has no receipt

- **WHEN** bounded reclaim finds no account and no protected reservation attribution
- **THEN** it fails rather than treating account absence as proof of cleanup

#### Scenario: A completed reclaim is repeated

- **WHEN** reclaim repeats for a complete receipt
- **THEN** it re-verifies covered absence and preserves the consumed UID

#### Scenario: Cleanup fails before account removal

- **WHEN** helper cleanup refuses a remaining object or cannot verify an absence
- **THEN** the reclaim job fails, teardown is not proven, and capacity remains unavailable until successful retry or a separately audited operator override

### Requirement: Host definitions are imported from a mounted document

The provisioning service MAY be configured with a host definitions document through `host_definitions_path`. At startup it MUST reconcile that document under the definition-document digest contract, with the document kind `hosts`: it applies the document only when it differs from the one last reconciled, and records the digest in the same transaction as the apply. An import through the host-definitions import API MUST reconcile regardless of the recorded digest and MUST NOT record one.

The startup import MUST run after resource-pool definitions, the fresh-site pool seed, and the stored-pool declaration check, and before capacity definitions. A configured document that is missing or cannot be applied MUST fail startup and record no digest.

#### Scenario: An operator adds a host to the document and restarts

- **WHEN** an operator adds an entry to the configured host definitions document and restarts the provisioner
- **THEN** the host is registered as the entry states, and work can be dispatched to it

#### Scenario: An unchanged document is present at restart

- **GIVEN** a host has been changed through the API since the last reconciliation
- **WHEN** the provisioner restarts with the same host definitions document
- **THEN** no reconciliation occurs and the API change survives

#### Scenario: An operator explicitly imports an unchanged document

- **WHEN** an operator submits through the import API a document whose digest matches the recorded one
- **THEN** the document is reconciled anyway
- **AND** the recorded startup digest is unchanged

#### Scenario: The document names a pool the pool document creates

- **WHEN** a fresh site starts with a pool document and a host document whose entry names one of its pools
- **THEN** the pool exists when the host is applied, and the host is registered in it

#### Scenario: Configured document is missing

- **WHEN** a host definitions path is configured but no document exists there
- **THEN** startup fails

#### Scenario: No host definitions are configured

- **WHEN** no host definitions path is configured
- **THEN** startup proceeds and leaves the registered hosts as they are

### Requirement: A host definitions entry declares the whole host

A host definitions document MUST hold a top-level `hosts` list whose entries use the host registration contract's field names: `host_id`, an optional `pool_id`, an optional `enabled`, and a `connection` of `kind`, a required `version`, and `public`. An explicit `null` `pool_id` MUST be read as an omitted one; an explicit `null` `enabled` is a value of the wrong type. An empty `hosts` list is a valid document that applies nothing. Applying an entry MUST register the host it names or replace that host's whole non-secret state: an omitted `pool_id` unplaces the host, an omitted `enabled` enables it, and the connection is replaced through its kind's codec, which keeps a stored protected key when the entry names no key path. An entry naming no key path for a host whose key is a key file MUST be refused naming the entry. A change of pool MUST go through the host pool-change hooks.

Each entry MUST be built through its kind's codec with the stored connection as the previous one, and the result compared with the stored host on connection kind, version, canonical public fields, and protected-value schemes, and on pool and enabled state. An entry equal to the stored host MUST write nothing, run no hook, and leave the host's update time unchanged.

#### Scenario: An entry omits the pool of a placed host

- **WHEN** a reconciled entry names a host placed in a pool and states no `pool_id`
- **THEN** the host is unplaced, through the pool-change hooks

#### Scenario: An entry omits `enabled` for a disabled host

- **WHEN** a reconciled entry names a host disabled through the API and states no `enabled`
- **THEN** the host is enabled

#### Scenario: An entry equals the stored host

- **WHEN** a document is reconciled whose entry states exactly the stored host's pool, enabled state, and connection
- **THEN** nothing is written for that host, no hook runs, and the host is reported unchanged

#### Scenario: An entry omits a field its codec defaults

- **GIVEN** a host stored with an `ssh` connection whose port is 22 and whose user is `root`
- **WHEN** a document is reconciled whose entry for that host states its pool, enabled state, and connection but omits `ssh_port` and `ssh_user`
- **THEN** the host is reported unchanged, nothing is written for it, and no hook runs

#### Scenario: An entry names no key for a host holding a key file

- **WHEN** a reconciled entry names a host whose key is a key file and its connection names no `key_path`
- **THEN** the document is refused naming that entry, and nothing from it is applied

#### Scenario: A document lists no hosts

- **WHEN** a document whose `hosts` list is empty is reconciled
- **THEN** nothing is written, and every registered host is reported as registered and not named

#### Scenario: An entry names no key for a host holding a protected key

- **WHEN** a reconciled entry names a host that holds a protected private key and its connection names no `key_path`
- **THEN** the host keeps its protected key unchanged

#### Scenario: An entry names no key for a new host

- **WHEN** a document entry names an unregistered host whose connection names no `key_path`
- **THEN** the document is refused naming that entry, and nothing from it is applied

### Requirement: A host definitions document retains the hosts it does not name

A reconciliation MUST leave every registered host the document does not name unchanged, its enabled state included, and MUST report those hosts: in the startup log, and in the import API's response. Hosts are never deleted.

#### Scenario: A document stops naming a host

- **WHEN** a document is reconciled that omits a host an earlier document or the API registered
- **THEN** that host remains as it was, enabled or not
- **AND** the reconciliation reports it as registered and not named

### Requirement: A host definitions document is validated whole and carries no credential

Host definitions validation MUST be strict and MUST run in two stages. It MUST report every structural problem with its location — unparseable YAML, a root that is not a mapping (an empty document included), a missing or non-list `hosts`, an unknown field, a missing `host_id`, `connection`, or connection `version`, a `host_id` named twice, or a value of the wrong type — and MUST NOT check a document with any structural problem against stored state. For a structurally valid document it MUST report every refusal stored state decides: a pool that does not exist, a connection its kind's codec refuses — a quoted number among its public fields included, since the codec types them strictly — and a pool move a pool-change hook refuses. The apply MUST continue past a refusal so that every refusal is reported. Any problem MUST leave the whole document unapplied with no digest recorded.

A host definitions document MUST NOT carry a credential: an entry stating connection secrets is a structural problem. A key is named by its file path.

The import API MUST answer with one response: whether it applied, the created, updated, and unchanged hosts, the registered hosts the document does not name, and every problem, each with its location and a code; a hook's refusal is coded `pool_change_refused`. An applying import with any problem MUST answer 422 with that response and apply nothing. An applying import whose commit meets a host another request registered after the document was evaluated MUST answer 409 and apply nothing, as a duplicate registration through the host API does. The import API MUST offer a validate-only mode that answers 200 with the problems and the planned creations, updates, and unchanged hosts, applying nothing.

#### Scenario: A document has several structural problems

- **WHEN** a document carries an unknown field, an entry with no connection, and two entries naming the same host
- **THEN** all three are reported with their locations and nothing is applied

#### Scenario: A document has no hosts list

- **WHEN** a document is empty, or has no `hosts` key
- **THEN** it is refused as structurally invalid, and nothing is applied

#### Scenario: A document has structural and stored-state problems

- **WHEN** a document has an unknown field in one entry and names an unknown pool in another
- **THEN** the unknown field is reported and the unknown pool is not
- **AND** nothing is applied

#### Scenario: A pool-change hook refuses a move at startup

- **WHEN** a changed document moves a host whose VM tunnels a buyer holds to a pool dialling another relay
- **THEN** startup fails naming the host, no entry from the document is applied, and no digest is recorded

#### Scenario: A pool-change hook refuses a move on import

- **WHEN** an operator imports a document whose entry makes a move a hook refuses
- **THEN** the import answers 422 with the refusal among its problems, coded `pool_change_refused`, and no host the document names is created or changed

#### Scenario: A document has a hook refusal and another stored-state problem

- **WHEN** an operator imports a document one of whose entries names an unknown pool while another makes a move a hook refuses
- **THEN** the import answers 422 reporting both problems, and nothing is applied

#### Scenario: An entry quotes its SSH port

- **WHEN** an operator imports a document one of whose entries states `ssh_port: "2222"` beside a valid entry
- **THEN** the import answers 422 reporting a connection the codec refuses at that entry's connection, and neither entry is applied

#### Scenario: An entry carries key material

- **WHEN** a document entry states `connection.secrets`
- **THEN** the document is refused naming that entry's location, and nothing is applied

#### Scenario: An operator validates a document

- **WHEN** an operator submits a document to the import API in validate-only mode
- **THEN** the import answers 200, and the response reports the problems and the planned creations, updates, and unchanged hosts
- **AND** nothing is applied

#### Scenario: Another request registers a named host during an import

- **WHEN** an applying import would create a host, and another request registers that host before the import commits
- **THEN** the import answers 409 and applies nothing

### Requirement: The host registry exports a canonical host definitions document

The host routes MUST offer an export at `GET /api/v1/hosts/definitions/export`, admitting the administrator, that returns every registered host as a host definitions document in a YAML body without any secret: a host holding a protected key appears with no key path. Its entries MUST be ordered by `host_id`, and each MUST state its host's pool and enabled state, so the export reads the same for the same registry and an entry never relies on the defaults an omitted pool or enabled state takes. A host whose connection kind no composed codec serves, or whose stored connection is at a version its kind's codec does not serve, MUST NOT be stated as an entry. Importing an unedited export MUST change nothing.

#### Scenario: An operator exports the registry and imports it unedited

- **WHEN** an operator exports the host registry and imports the result without editing it
- **THEN** every host is reported unchanged, and nothing is written

#### Scenario: A host holds a protected key

- **WHEN** the registry holds a host registered with embedded key material
- **THEN** its exported entry carries no key path and no secret, and importing it keeps the protected key

#### Scenario: A host is stored at an unserved connection version

- **WHEN** the registry holds a host stored at `ssh` version 1
- **THEN** the export emits no entry for that host
- **AND** importing that export leaves the host unchanged and reports it as registered and not named

#### Scenario: A host's connection kind is not served

- **WHEN** the registry holds a host whose connection kind no composed codec serves
- **THEN** the export emits no entry for that host, and states every other host

### Requirement: Startup reads no INI inventory

The provisioning service MUST NOT read an INI inventory at startup. `inventory_ini` and `inventory_path` are retired settings: a configuration stating either in any layer MUST refuse startup, naming `host_definitions_path`, whatever value it states, an empty one included. No packaged configuration states either. The INI inventory format MUST remain only the input of the Ansible implementation's host import route.

#### Scenario: A configuration states a retired inventory setting

- **WHEN** the provisioning service starts with a configuration stating `inventory_ini` or `inventory_path`
- **THEN** it refuses to start, naming the setting and `host_definitions_path`

#### Scenario: A configuration states an empty `inventory_ini`

- **WHEN** the provisioning service starts with a profile stating `inventory_ini: ""`
- **THEN** it refuses to start, naming `inventory_ini` and `host_definitions_path`

#### Scenario: The packaged configuration is started unchanged

- **WHEN** the provisioning service starts with its packaged settings and any packaged profile, and no operator configuration
- **THEN** no retired inventory setting is refused

#### Scenario: An operator imports an INI inventory

- **WHEN** an operator submits an INI inventory to `POST /api/v1/hosts/import`
- **THEN** the Ansible implementation's route applies it as before, and no startup digest is read or recorded

### Requirement: Disabling a host keeps new deliveries off it

Disabling a registered host MUST keep new deliveries off it: no capacity
declaration naming it, in a backed pool whose provider needs a host, MAY be
admitted against, placed on, or projected enabled while it is disabled. Work
already placed on it MUST be unaffected: an assignment made before the host was
disabled keeps the host, its create waits at dispatch until the host is enabled
again, and teardown and operator jobs run against the host. Enabling the host MUST
lift that restriction: its declarations are then offered as any other declaration
is, subject to their own `enabled`, their pool and its relay, fit, and
availability. The host authority MUST report the hosts it registers and has
enabled, as their identifiers, to the compute composition. The composition MUST
supply the site authority, for admission and its projections, and settlement
scheduling the hosts taking new delivery: those hosts, less every host placed in,
or with a declaration in, a pool referencing a disabled relay ("Disabling a relay
drains it").

#### Scenario: A host is disabled

- **WHEN** an operator disables a host named by an enabled declaration in a backed
  pool whose provider needs a host
- **THEN** a new claim is neither admitted against nor placed on that declaration,
  and the declaration is projected not enabled

#### Scenario: A disabled host already holds an assignment

- **GIVEN** an assignment placed on a host before it was disabled
- **WHEN** the assignment's create is dispatched while the host is disabled
- **THEN** the create is refused and retried, and is submitted once the host is
  enabled again

#### Scenario: A disabled host is enabled again

- **GIVEN** an enabled declaration, in an enabled backed pool whose provider needs
  a host, naming a disabled host
- **WHEN** an operator enables the host
- **THEN** the declaration is again admitted against, placed on, and projected
  enabled as any other eligible declaration is

#### Scenario: A declaration is itself disabled when its host is enabled again

- **GIVEN** a disabled declaration naming a disabled host
- **WHEN** an operator enables the host
- **THEN** the declaration is still neither admitted against, placed on, nor
  projected enabled

### Requirement: Ansible output is kept only redacted unless an operator configures otherwise

The provisioning service's packaged Ansible configuration MUST NOT name a log file. The output of a playbook run MUST be kept only as the job's logs, redacted, and the output of a connectivity check, including the text of an error running it, MUST be returned only redacted in the check's result: the value of a `password` field, an SSH identity-file argument, and an `sshpass` password are replaced. A probe runs no domain's playbook, and its inventory names a key only by the path of a transient file, so no domain's secret variable reaches its output. An operator whose `ansible_cfg` names a configuration stating a log file receives Ansible's unredacted output there, and the service MUST NOT override that configuration.

#### Scenario: A playbook runs under the packaged configuration

- **WHEN** a real playbook runs and the profile names no `ansible_cfg`
- **THEN** no Ansible log file is written, and the job's logs hold its redacted output

#### Scenario: A connectivity check's output carries a secret

- **WHEN** the output of a connectivity check contains the value of a `password` field, an SSH identity-file argument, or an `sshpass` password
- **THEN** the check's result carries that output with the value redacted

#### Scenario: An operator configures a log file

- **WHEN** the profile's `ansible_cfg` names a configuration stating `log_path`
- **THEN** the service runs Ansible under that configuration unchanged

### Requirement: A protected key that cannot be decrypted is named, not hidden

When an `ssh` connection's protected private key cannot be decrypted with the configured key, because it was protected under another key, its ciphertext is not a token the configured key can read, or no key is configured, the codec MUST raise an error naming the host and how to recover, carrying no ciphertext or key material. The caller MUST give the codec the host's id, so that every caller reports one failure with one message. A job MUST fail with that message and MUST NOT be retried, since a retry meets the same configuration. A connectivity check MUST answer the host unreachable with that message as its detail. Once any Ansible executor is real, the Ansible readiness component MUST report itself not ready, naming the host, MUST report every other host as it would without it, and MUST check a protected key only by decrypting it in memory. A stored protected value with no ciphertext, which no write stores, is not a connection the host authority can read: every read returning that host's connection fails, a listing as a whole, and the Ansible readiness component reports the host registry unreadable and no host.

#### Scenario: A job runs against a host whose key was protected under another key

- **WHEN** a job is dispatched against a host whose protected key does not decrypt under the configured key
- **THEN** it fails, unretried, with an error naming the host and carrying no ciphertext, and no key file remains

#### Scenario: A connectivity check meets such a host

- **WHEN** an operator checks that host's connectivity
- **THEN** the result is unreachable, with the same reason as its detail

#### Scenario: System status is read with such a host enabled

- **WHEN** system status is read while that host is enabled and an Ansible executor is real
- **THEN** the `ansible` component is not ready, its reasons naming the host, and its key is reported as not existing, while every other enabled host's key is reported as it would be without it

### Requirement: Bare-metal delivery enters through the core fulfillment hook

Bare-metal payment settlement and the Alkahest ready continuation MUST start delivery by calling core's `fulfill_domain` with a `StorefrontFulfillmentContext`, never by calling the bare-metal fulfillment service directly. The registered bare-metal hook MUST build its service and the compute delivery path from the clients in the context's `ports` and the storefront's lifecycle in its `domain_input`, so every bare-metal delivery passes end-service admission and core's check that the result keeps the deal's negotiation, settlement reference and site.

#### Scenario: A bare-metal payment deal settles

- **WHEN** a bare-metal buyer's payment receipt verifies
- **THEN** settlement calls `fulfill_domain`, the hook runs the delivery path with admission, and core validates the returned identities

#### Scenario: The hook is called without the storefront's lifecycle

- **WHEN** the bare-metal hook is invoked with no lifecycle in `domain_input`
- **THEN** it refuses before any capacity or fulfillment call

### Requirement: A VM host's diagnostics are read through an operator job

The VM operator surface MUST offer a host diagnostics action that runs as a job on a
registered host, like the VM list, and reports its boot identity, uptime, kernel, the
count of running guests, and for `libvirtd.service`, `frpc-buyers.service` and an
optional caller-named management unit, the unit's active state, invocation ID, main PID,
restart count, active-enter time and result. A caller-named unit MUST be a systemd
service unit name, matching systemd's unit-name syntax with the `.service` type, or be
refused before any job is queued, since only a service has a main PID and a restart
count. The operator client MUST submit the action as it submits every operator action,
returning the job's submission, and MUST offer a typed parse of a succeeded job's result
that refuses a malformed fact, naming the field; the client MUST NOT wait on the job. In
the mock profile the action MUST answer with default output rendered from the job's
parameters.

#### Scenario: Diagnostics are read from a real host

- **WHEN** an operator requests host diagnostics naming a management unit
- **THEN** a job runs on that host and its typed result reports each unit's invocation
  ID and restart count

#### Scenario: An invalid unit name is named

- **WHEN** the request names a management unit that is not a systemd service unit name
- **THEN** it is refused and no job is queued

#### Scenario: A diagnostics job reports a malformed fact

- **WHEN** a succeeded diagnostics job's result lacks a reported field or carries one
  of the wrong type
- **THEN** the typed parse refuses it naming the field, and returns no partial result

#### Scenario: A mock-profile host is diagnosed

- **WHEN** the provisioning service runs its mock profile
- **THEN** the diagnostics job succeeds with default output the typed result parses

### Requirement: Host inventory is connection identity, not capacity

Host inventory records MUST describe how to reach and dispatch work to a machine —
addressing, credentials, machine alias, pool membership, and enabled state — and
MUST NOT be the authoritative source of a Physical Resource's sellable capacity.
Capacity projection MUST NOT read host inventory records for capacity,
attributes, or connection identity, and MUST NOT project a host that no capacity
declaration names. A host record is joined to a capacity declaration only where
its connection is used: at dispatch. Site admission, settlement scheduling, and
capacity projection MUST learn of hosts only the identifiers of those taking new
delivery, as the compute composition reports them.

#### Scenario: Host inventory is inspected for capacity authority

- **WHEN** the projection path is traced from host inventory to published capacity
- **THEN** no host inventory record contributes capacity or attributes to the
  projection, and the projection reads of hosts only the identifiers of those
  taking new delivery

#### Scenario: A host has no capacity declaration

- **WHEN** no capacity declaration names a registered host
- **THEN** the projection contains no entry for that host
- **AND** no entry with empty or omitted capacity is published in its place

### Requirement: Host writes create no capacity declaration

A compute provisioner MUST NOT create a capacity declaration from a host record on any host write: not when a host definitions document is applied, at startup or through its import API, not when an INI inventory is submitted through the host import API, and not when a host is created or updated through the individual host API. Capacity MUST be declared only through capacity registration, a capacity-definitions document, or capacity import.

A host MUST be treated as already declared when any declaration names it as its
`host_id`, which is also the only rule the capacity projection uses to correlate
declarations to hosts.

#### Scenario: Deployment configured only through host inventory

- **WHEN** a provisioner applies a host definitions document, at startup or through its
  import API, or an INI inventory through the host import API, and no capacity
  declarations exist
- **THEN** the hosts are registered, no capacity declaration is created for them, and
  the capacity projection contains no entry for them

#### Scenario: A host has no GPUs

- **WHEN** a host is registered for a machine without GPUs
- **THEN** no declaration is created for it, as for any host

#### Scenario: A declaration's resource id differs from its host

- **WHEN** a declaration whose resource id differs from a host's `host_id` names that
  host as its `host_id`
- **THEN** the host is treated as declared

#### Scenario: A host is created through the individual host API

- **WHEN** an operator creates a host through the individual host API
- **THEN** no declaration is created, and the host's capacity is declared through the
  capacity administration surface

### Requirement: A host record carries no hardware description

A host record MUST NOT carry a GPU count, a GPU model, or any other description of the
machine's hardware: a Physical Resource's hardware is stated only by its capacity
declaration. The host API's create, update, and response models MUST NOT define such a field,
and a request carrying `gpu_count` or `gpu_model` MUST be accepted with those fields ignored,
as any field the models do not define is. The INI inventory format MUST NOT read `gpus=` or
`gpu_model=`; like any variable it does not read, they are ignored without a warning.

#### Scenario: A host is created with GPU fields

- **WHEN** an operator creates a host through the host API with a body carrying `gpu_count`
  and `gpu_model`
- **THEN** the host is created, and neither its stored record nor its response carries a GPU
  field

#### Scenario: An inventory line carries GPU variables

- **WHEN** host inventory is applied from an INI line carrying `gpus=8 gpu_model=H200`
- **THEN** the host is registered from its connection fields and its pool, and nothing is
  recorded or reported for the GPU variables

### Requirement: Provisioning time is configured and set on its system surface

The compute provisioning service MUST install its process time source from `time.source`, `"wall"` by default or `"injected"`. Under injected time it MUST serve `POST /api/v1/system/time` behind its administrator authentication, taking `{"now": <Unix seconds>}`, answering `{"source": "injected", "now": <Unix seconds>}` and refusing an earlier instant with `409 time_moves_forward` and an invalid body with `422 invalid_time`; its system status, `GET /api/v1/system/status`, MUST carry the time section. Its lease watchdog, lease termination and job engine MUST read the process time source for every instant they record or compare. The provisioning client MUST offer the setting call.

#### Scenario: A truncated lease ends at the set instant

- **WHEN** a lease truncated to 1794822300 is held by the paused lease watchdog, provisioning is set to 1794822300, and one watchdog cycle is stepped
- **THEN** the lease ends by expiry with effective instant and claimed deadline 1794822300

#### Scenario: A termination is stamped in lane time

- **WHEN** an injected provisioning service at 1794822300 terminates a lease
- **THEN** the lease-ended report states effective instant 1794822300

### Requirement: Disabling a relay drains it

Disabling a relay MUST drain it: it stops new work on the relay and lets the work already holding a lease on it run to its end, for a VM guest and a bare-metal grant alike. While a relay is disabled, no host in a pool referencing it MAY be among the hosts taking new delivery that the compute composition reports to the site authority, so no claim is admitted against, placed on, or projected enabled for those hosts' declarations; and fulfillment preparation MUST refuse to lease a port on it. A create whose lease was allocated before the disable, and every teardown and reclaim of a delivery leased on the relay, MUST run.

Once a relay is disabled, no lease MUST be allocated on it, whoever asks: the allocator MUST refuse a new owner on a disabled relay, reading the relay under a lock that a concurrent disable cannot pass, so that a disable committed while an acceptance is in flight either waits for it or is seen by it. An owner already holding an active lease on the relay MUST still receive that lease when allocation is repeated. The set of a disabled relay's active leases therefore only shrinks.

Disabling MUST be reversible. Enabling the relay again MUST return its pools' hosts to new delivery and allow allocation on it, whether or not it has drained; disabling removes no proxy, releases no lease, and changes neither the token nor a grant key.

Removing the relay server is its operator's, outside this repository, once the relay has drained. Nothing in the provisioning service deletes a relay: a drained relay's row is kept, disabled, as the record its leases, retired keys, and pool references point at, and it keeps holding its rendezvous, so a server later reinstated at the same rendezvous is the same relay, enabled again.

#### Scenario: A relay is disabled while it carries deliveries

- **GIVEN** a relay holding active leases for a VM guest and a bare-metal grant
- **WHEN** an operator disables the relay
- **THEN** no new claim is admitted against or placed on a declaration of a host in a pool referencing it, those declarations are projected not enabled, and the guest's teardown and the grant's reclaim run when their leases end and release their ports

#### Scenario: A claim reaches fulfillment on a disabled relay

- **WHEN** fulfillment preparation runs for a pool whose relay is disabled
- **THEN** it refuses before leasing a port, naming the relay

#### Scenario: A new owner asks the allocator for a port on a disabled relay

- **GIVEN** a disabled relay, and an owner already holding an active lease on it
- **WHEN** allocation is requested on the relay for a new owner, standalone or in a caller's transaction, and again for the existing owner
- **THEN** the new owner is refused and no lease is recorded for it, and the existing owner receives the lease it already holds

#### Scenario: A relay is disabled while an acceptance is in flight

- **WHEN** a relay's disable commits while a fulfillment acceptance that read the relay enabled has not yet committed
- **THEN** either the disable waits until the acceptance commits, its lease among the relay's active leases, or the acceptance is refused and the relay holds no lease from it; the relay is never reported drained and then holds a new lease

#### Scenario: A relay disabled by mistake is enabled again before it drains

- **GIVEN** a disabled relay still holding active leases
- **WHEN** an operator enables it again
- **THEN** its pools' hosts take new delivery again, allocation on it resumes, and the deliveries it carried were never interrupted

#### Scenario: The definition document stops listing a drained relay

- **WHEN** a relay definition document that listed a relay is reconciled without it
- **THEN** the relay is left as it is, neither deleted nor changed

### Requirement: A relay reports whether it has drained

Every relay read the administrator receives MUST report the relay's number of active leases as `active_lease_count`, and whether it has drained as `drained`: true exactly when the relay is disabled and holds no active lease. An enabled relay MUST NOT be reported drained. Whether a released lease's grant has expired MUST NOT bear on it: a released lease has no proxy left to admit, and once the relay's server, or on a shared relay its keys, is removed, no grant it signed admits anything. The relay's operator relies on `drained` to know the relay may be removed.

Both fields MUST be required in the typed relay response, with no default, so that a client reading a service that does not report them fails to parse the response rather than reading an unknown as drained or not drained.

#### Scenario: A disabled relay still carries a lease

- **WHEN** the administrator reads a disabled relay holding one active lease
- **THEN** the read reports `active_lease_count` 1 and `drained` false

#### Scenario: A disabled relay's last lease is released

- **WHEN** the administrator reads a disabled relay after its last active lease is released, while that lease's grant has not yet expired
- **THEN** the read reports `active_lease_count` 0 and `drained` true

#### Scenario: An enabled relay holds no lease

- **WHEN** the administrator reads an enabled relay holding no active lease
- **THEN** the read reports `drained` false

#### Scenario: A client reads a service that does not report the drain

- **WHEN** the typed relay response parses a relay read carrying neither `active_lease_count` nor `drained`
- **THEN** parsing fails, and no drained value is reported

### Requirement: A relayed delivery's relay is its declaration's pool's

A relayed delivery's port MUST be leased on the relay its capacity declaration's pool references, whatever pool, if any, its host is placed in. The job that adds the delivery's proxy MUST point the host's buyer-facing client at that relay — its address, port and admission token — before adding the proxy, restarting the client only when that baseline or its service unit changes. A host has at most one capacity declaration, a pool's relay reference cannot change while the pool holds a lease, and a declaration MUST NOT move to another pool while a reservation holds capacity against it, so every delivery on a host is leased on one relay at a time, and that relay is the one the host's client dials.

#### Scenario: A host placed under another relay delivers through its declaration's

- **GIVEN** a host placed in a pool referencing relay R2, whose capacity declaration sits in a pool referencing relay R1
- **WHEN** a relayed create is accepted and dispatched for that declaration
- **THEN** its port is leased on R1, and its job carries R1 as its relay

#### Scenario: An unplaced host delivers through its declaration's relay

- **GIVEN** a host placed in no pool, whose capacity declaration sits in a pool referencing a relay
- **WHEN** a relayed create is accepted and dispatched for that declaration
- **THEN** its port is leased on that relay, and its job carries it as its relay

#### Scenario: A proxy is added on a host whose client names another relay

- **WHEN** a job adds a buyer proxy on a host whose client baseline names another relay than the job's
- **THEN** the baseline is rewritten to the job's relay address, port and token, the client is restarted, and the proxy is added

#### Scenario: A declaration holding a lease is moved to a pool on another relay

- **GIVEN** a capacity declaration in a pool referencing relay R1, whose reservation holds a relay port lease on R1
- **WHEN** the declaration is moved to a pool referencing relay R2
- **THEN** the move is refused, and the declaration stays in its pool

### Requirement: A concurrent allocation for one owner receives that owner's lease

Allocation MUST read whether the owner already holds an active lease after it takes the relay's lock and before it refuses a missing or disabled relay, not before the lock, so an allocation that waited on that lock receives a lease committed for the same owner meanwhile, and an owner already holding a lease on a disabled relay still receives it. When a claim fails a uniqueness constraint, allocation MUST read the owner's active lease again and return it when one exists, and MUST move on to another port only when none does. For a relay that exists, `RelayWindowExhaustedError` MUST be raised only when every port in its window is held or quarantined; a relay that does not exist is refused with the same error, since no port can be leased on it. The two constraints MUST be told apart by reading the leases again, not by the database's constraint name, so the rule holds on SQLite and PostgreSQL alike.

#### Scenario: A claim for the owner waited on the relay's lock

- **WHEN** an allocation for an owner waits on the relay's lock while another allocation for the same owner commits a lease
- **THEN** it returns that lease and claims no port

#### Scenario: The owner's lease is committed on another relay meanwhile

- **WHEN** an allocation for an owner finds no lease, and its claim then fails because a lease for the same owner was committed meanwhile
- **THEN** it returns the owner's lease rather than trying further ports, and raises no `RelayWindowExhaustedError`

#### Scenario: Another owner holds the port

- **WHEN** a claim fails because another owner holds the port
- **THEN** allocation selects another free port, and raises `RelayWindowExhaustedError` only once every port in the window is held or quarantined

#### Scenario: An owner's lease on a draining relay is read after the lock

- **WHEN** an allocation for an owner already holding an active lease on a disabled relay takes that relay's lock
- **THEN** it returns the owner's lease, and raises no `RelayDisabledError`

### Requirement: A job records that its execution is starting before it starts

An executor MUST report that a job's execution is starting immediately before it starts anything that can act on the host — the Ansible executor before it spawns the playbook — and the job authority MUST record that instant on the job, as `execution_started_at`, from the process's time source, before the executor goes on. When the instant cannot be recorded, or the job is no longer running — cancelled since it was claimed — the report MUST fail, the executor MUST NOT start the execution, and the attempt fails, leaving a cancelled job cancelled. A later attempt MUST keep the first recorded instant. A retry MUST NOT clear the recorded instant or the recorded execution handle.

A job's execution never started when the job is `failed`, not `cancelled`, records neither `execution_started_at` nor an execution handle, and records when it finished (`finished_at`). A job that reached a terminal status before `finished_at` existed MUST NOT be classified as never started, whether or not it records an execution handle: its engine recorded the handle only after spawning the playbook. A recorded start without a handle MUST count as started.

#### Scenario: A job is refused before its playbook runs

- **WHEN** a job fails before its executor starts a playbook — its host is unregistered, its action unsupported, or its codec, inventory, host key or relay refuses it
- **THEN** the job records no `execution_started_at` and no execution handle, and its execution never started

#### Scenario: A job's playbook ran and failed

- **WHEN** a job's playbook is started and the job then fails
- **THEN** the job records when its execution started, and its execution started

#### Scenario: The start cannot be recorded

- **WHEN** the job authority cannot record that a job's execution is starting
- **THEN** no playbook is spawned for that attempt, and the attempt fails

#### Scenario: A job is cancelled before its start is recorded

- **WHEN** a job claimed by the engine is cancelled before its executor reports that its execution is starting
- **THEN** the report fails, no playbook is spawned, and the job stays `cancelled` with no `execution_started_at`

#### Scenario: A retried job keeps its first start

- **WHEN** a job whose execution started on one attempt is retried and starts again
- **THEN** its `execution_started_at` stays the instant of its first start

#### Scenario: A playbook is spawned and its handle cannot be recorded

- **WHEN** a job's playbook is spawned and recording its execution handle fails
- **THEN** the job's recorded start remains, and its execution counts as started

#### Scenario: A job finished before starts were recorded

- **WHEN** a failed job that reached its terminal status before `execution_started_at` and `finished_at` existed, and records no execution handle, is classified
- **THEN** it is not classified as never started

### Requirement: A teardown that never started is run again under a new job identity, within a bound

When a fulfillment's teardown job failed and its execution never started, the compute family's job-backed provider MUST run the teardown again under a new job identity, within a bound. A teardown job whose execution started, or that was cancelled, MUST NOT be run again: its teardown stays failed, and its capacity held, until an operator verifies the host and force-releases it.

Dispatching a teardown MUST adopt the reservation's latest teardown job, unless that job's execution never started and a rerun is ready; then it MUST submit rerun *n* under the job identity `"{reservation}:teardown:rerun-{n}"`, where *n* counts the teardown jobs already bound to the reservation, with the parameters of the teardown operation prepared before. A first teardown keeps the identity `"{reservation}:teardown"`. A dispatch that finds the rerun it submitted earlier as the latest job MUST adopt it. The fulfillment's teardown metadata MUST name the latest teardown job; its create job and the lease's release handle are unchanged.

The job authority MUST record when a job reaches a terminal status, as `finished_at`, from the process's time source. Rerun *n* is ready once the previous teardown job's `finished_at` is the job retry policy's delay after *n* − 1 retries in the past. No more than `teardown_rerun_limit` reruns are run. `teardown_rerun_limit` MUST default to 3; 0 disables reruns, and the provisioning service MUST refuse to start with a negative value. One compute-owned predicate MUST decide whether a teardown is not rerunnable, waiting for a rerun, ready for one, or has spent its reruns, from every teardown job bound to the reservation — each one's status, whether its execution started, its `finished_at`, and its order — read in one unpaginated read; dispatch, the release status, and operator reporting MUST all use it. A compensating teardown is run again by the same rule and keeps the reason `create_compensation`.

#### Scenario: A teardown fails before its playbook starts

- **WHEN** a fulfillment's teardown job fails and its execution never started
- **THEN** once the rerun's delay has passed since the job's `finished_at`, the teardown is dispatched again under `"{reservation}:teardown:rerun-1"`, and the fulfillment's teardown metadata names the new job

#### Scenario: A rerun's delay has not passed

- **WHEN** a teardown job failed without starting, and the rerun's delay has not yet passed since its `finished_at`
- **THEN** no rerun is submitted yet, and the release status reports the teardown still in progress

#### Scenario: A teardown left by an upgrade

- **WHEN** a fulfillment's latest teardown job failed before `finished_at` existed and records no execution handle
- **THEN** no rerun is submitted, and the teardown stays failed with its capacity held for an operator

#### Scenario: A rerun succeeds

- **WHEN** a teardown's rerun succeeds
- **THEN** the fulfillment reaches `torn_down`, and the reservation's capacity is released through its lease without an operator

#### Scenario: A teardown's playbook ran and failed

- **WHEN** a fulfillment's teardown job fails after its execution started
- **THEN** no further teardown job is submitted, and the teardown stays failed with its capacity held for an operator

#### Scenario: A teardown job was cancelled

- **WHEN** a fulfillment's teardown job was cancelled before its execution started
- **THEN** no rerun is submitted

#### Scenario: The reruns are spent

- **WHEN** a teardown has failed without starting `teardown_rerun_limit` times after its first attempt
- **THEN** no further teardown job is submitted, and the release status reports the teardown failed, saying its execution never started and how many reruns were spent

#### Scenario: Dispatch is repeated after a rerun was submitted

- **WHEN** a dispatch submitted a rerun and stopped before recording it, and dispatch runs again
- **THEN** it adopts the rerun as the reservation's latest teardown job and submits no other

#### Scenario: A compensating teardown fails before its playbook starts

- **WHEN** a compensating teardown's job fails and its execution never started
- **THEN** it is run again by the same rule, and the fulfillment keeps the reason `create_compensation`

#### Scenario: Reruns are disabled

- **WHEN** `teardown_rerun_limit` is 0 and a teardown job fails without starting
- **THEN** no rerun is submitted, and the teardown stays failed for an operator

#### Scenario: The rerun limit is negative

- **WHEN** the provisioning service is configured with a negative `teardown_rerun_limit`
- **THEN** it refuses to start, naming the setting

### Requirement: A host's pinned keys are stated or captured by an operator

An `ssh` connection MAY state `host_keys`: a non-empty list of OpenSSH public keys, each its key type and base64 encoding without a comment, which the codec MUST parse and MUST refuse when empty or malformed. The keys a host's connection states are its pin. A submission that omits `host_keys` MUST keep the stored pin, whatever else it changes, the connection's `ssh_host` and `ssh_port` included. The host definitions document and its canonical export MUST carry `host_keys` as a public field; the INI import carries none and MUST keep a stored pin. A pin MUST be replaced only by a submission stating other keys or by a capture with `replace`.

A connectivity check of a host with no pin MUST connect accepting the key the host presents into a file it discards, MUST store nothing, and MUST report the presented key's type and SHA-256 fingerprint with the endpoint `[ssh_host]:ssh_port`; a check of a pinned host MUST report whether the presented key matches the pin. `POST /api/v1/hosts/{host}/host-keys/capture`, admitted to the administrator alone, MUST probe the host again and MUST record the presented key as the host's pin only when its fingerprint equals the one the request names. It MUST answer 404 for an unknown host; 422 naming the kind for a host whose connection kind presents no key, and 422 naming the field for an empty or malformed fingerprint; and, recording nothing, 409 with the code `host_key_mismatch` naming the endpoint and the presented fingerprint when the host presents another key, 409 with the code `host_key_pinned` naming the pinned fingerprints for a host that already has a pin unless the request states `replace`, and 409 with the code `no_host_key_presented` naming the endpoint and the probe's reason when the probe reaches no SSH handshake. A capture that records a pin MUST answer with the endpoint and the pinned fingerprints. The provisioning family client MUST offer the capture with the fingerprint and an optional `replace`, and MUST surface each refusal's code.

#### Scenario: A host is registered with its key

- **WHEN** an operator registers a host whose `ssh` connection states `host_keys: ["ssh-ed25519 AAAAC3Nz…"]`
- **THEN** the host is stored with that pin, and its read and the export carry it

#### Scenario: A connection states an empty pin

- **WHEN** a host is submitted with `host_keys: []`
- **THEN** the submission is refused naming the field, and nothing is stored

#### Scenario: An update omits the pin

- **WHEN** a pinned host is updated with a connection that changes its `ssh_port` and states no `host_keys`
- **THEN** the host keeps its pin at the new port

#### Scenario: An operator checks an unpinned host

- **WHEN** an operator checks connectivity to a host with no pin
- **THEN** the result reports the presented key's fingerprint and endpoint, and no pin is stored

#### Scenario: An operator captures the key they compared

- **WHEN** an operator captures an unpinned host's key naming the fingerprint the host presents
- **THEN** the presented key becomes the host's pin

#### Scenario: The host presents another key at capture

- **WHEN** an operator captures a host's key naming a fingerprint other than the one the host presents
- **THEN** the capture answers 409 with `host_key_mismatch` naming the presented fingerprint, and no pin is stored

#### Scenario: A capture meets a pinned host

- **WHEN** an operator captures a pinned host's key without `replace`
- **THEN** the capture answers 409 with `host_key_pinned`, and the pin is unchanged

#### Scenario: An operator replaces a pinned host's key by capture

- **WHEN** an operator captures a pinned host's key with `replace`, naming the fingerprint the host presents
- **THEN** the presented key becomes the host's pin in place of the old one

#### Scenario: A capture reaches no handshake

- **WHEN** an operator captures the key of a host whose probe times out or is refused before any key is presented
- **THEN** the capture answers 409 with `no_host_key_presented` naming the endpoint and the probe's reason, and no pin is stored

#### Scenario: A capture names a malformed fingerprint

- **WHEN** an operator captures a host's key naming an empty fingerprint, or one that is not `SHA256:` followed by base64
- **THEN** the capture answers 422 naming the field, and no probe runs

#### Scenario: A capture names an unknown host or a kind without keys

- **WHEN** an operator captures the key of a host that is not registered, or of one whose connection kind presents no key
- **THEN** the capture answers 404 for the unknown host, and 422 naming the kind for the other

#### Scenario: A connectivity check reaches no handshake

- **WHEN** an operator checks connectivity to a host that presents no key before the probe fails
- **THEN** the result is unreachable with the probe's reason, and its `host_key` is null

#### Scenario: An INI import names a pinned host

- **WHEN** an inventory naming a pinned host is imported
- **THEN** the host keeps its pin

### Requirement: The Ansible executor reaches only hosts matching their pinned key

Every inventory the Ansible executor or its connectivity probe renders MUST verify the host's key against its pin: a transient, owner-only `known_hosts` holding the pin under `[ssh_host]:ssh_port`, removed when the run ends as a decrypted key file is, and host variables enabling strict checking against that file alone, which no Ansible configuration an operator names can override. Before recording a job's execution start, the Ansible executor MUST make one SSH connection to the host against its pin that runs nothing on the host. A host with no pin, unless it is pending adoption, or whose presented key matches no pinned key, MUST fail the job with no execution start recorded, unretried, with an error naming the host, its endpoint, the presented and pinned fingerprints, and how to recover, carrying no key material. A connectivity check of a pinned host whose key does not match MUST answer it unreachable with the same reason. Once any Ansible executor is real, readiness MUST name every enabled host with no pin. The mock executor reaches no host and MUST NOT read pins.

#### Scenario: A job runs against a pinned host

- **WHEN** a job is dispatched against a host whose presented key matches its pin
- **THEN** the playbook runs with strict host-key checking against a transient `known_hosts`, which is removed when the run ends

#### Scenario: A host presents another key

- **WHEN** a job is dispatched against a host whose presented key matches no pinned key
- **THEN** the job fails before its execution start is recorded, unretried, with an error naming the host, its endpoint and both fingerprints, and no playbook runs

#### Scenario: A teardown is refused for its host key

- **WHEN** a teardown is refused for its host's key and the operator then captures the host's new key
- **THEN** the teardown counts as never started and is run again

#### Scenario: A job meets an unpinned host

- **WHEN** a job is dispatched against a host with no pin that is not pending adoption
- **THEN** it fails before any connection with an error naming the host and how to pin it

#### Scenario: An operator's configuration turns checking off

- **WHEN** the profile's `ansible_cfg` names a configuration stating `host_key_checking = False` and its own `ssh_args`
- **THEN** the command a job runs still checks the host strictly against its pin

#### Scenario: A lane runs the mock executor

- **WHEN** a job runs under the mock executor against a host registered with no pin
- **THEN** it runs as it would without pins

### Requirement: Hosts deployed before pins are adopted before their first job

The provisioning migration that rewrites `ssh` connections to version 3 MUST mark every host it rewrites as pending adoption, on the host record outside its connection; no other write marks a host, and neither the host definitions document nor the export carries the mark. For a pending host, the Ansible executor's check before a job's start, and a connectivity check, MUST connect accepting the presented key into an empty file, running nothing on the host, and MUST record that key as the host's pin and clear the mark in one write that takes effect only while the host is still pending. Whichever adoption's write takes effect, a job MUST then make its check before the start against the committed pin, as for any pinned host, and its playbook MUST be checked against that committed pin, never against the key the job observed. A submission stating `host_keys`, or a capture, MUST clear the mark; a capture that meets a host an adoption has pinned answers as for any pinned host. Once any Ansible executor is real, readiness MUST list pending hosts without reporting itself not ready for them.

#### Scenario: A deployed host's first job after the upgrade

- **GIVEN** a host the version-3 migration marked pending adoption
- **WHEN** a job is dispatched against it
- **THEN** the key it presents becomes its pin, the mark is cleared, and the playbook runs checked against that pin

#### Scenario: Two first jobs adopt one host

- **GIVEN** a host pending adoption
- **WHEN** two jobs against it are dispatched together and their adopting connections are answered with different keys
- **THEN** exactly one key becomes the pin, and the job whose key lost fails before its execution start is recorded, with no playbook run against the key it observed

#### Scenario: A capture races an adoption

- **GIVEN** a host pending adoption
- **WHEN** a job's adoption commits a pin before an operator's capture without `replace` reaches it
- **THEN** the capture answers 409 with `host_key_pinned`, and the adopted pin is unchanged

#### Scenario: A host registered after the upgrade

- **WHEN** a host is registered with no pin after the migration ran
- **THEN** it is not pending adoption, and a job against it is refused until it is pinned

#### Scenario: An operator pins a pending host

- **WHEN** an operator states `host_keys` for a pending host, or captures its key
- **THEN** the mark is cleared, and the stated or captured key is its pin

### Requirement: A VM guest reaches no other guest on its host

Every VM guest MUST be created with its interface's bridge port isolated and with libvirt's `clean-traffic` filter binding it to its MAC address and the address it leased by DHCP. VM host preparation MUST drop forwarding from the guests' bridge back to it, in a chain of the host kit's own reached before any rule libvirt or UFW installs, and MUST keep that rule first across a restart of libvirt, a reload of UFW, and a reboot. A host whose libvirt is older than 6.1 or lacks the nwfilter driver's `clean-traffic` filter, whose virt-install is older than 3.0, or which lacks `ebtables`, MUST fail host preparation naming each item missing. A guest's address discovery, DHCP reservation, and teardown are unchanged.

#### Scenario: A guest probes another guest on its host

- **GIVEN** two guests running on one host
- **WHEN** one sends ARP, ICMP and TCP to the other, directly or through the bridge's gateway
- **THEN** none reaches the other guest

#### Scenario: A guest claims another guest's address

- **WHEN** a guest sends ARP claiming the address another guest leased
- **THEN** the frames are dropped, and the other guest's buyer connections still reach it

#### Scenario: A GPU guest is created

- **WHEN** a guest with a passed-through GPU is created
- **THEN** its interface is isolated and filtered as a CPU guest's is

### Requirement: A VM guest reaches only DHCP and DNS on its host and no undeclared private destination

VM host preparation MUST accept, from the guests' bridge to the host, only DHCP, DNS to the bridge's address, and traffic of connections already established, and MUST drop everything else. It MUST drop forwarding from the guests' bridge to link-local addresses and to private ranges (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `100.64.0.0/10`), except traffic of connections already established and each destination the host-kit variable `guest_allowed_private_destinations` lists, which is empty by default. On a host whose kernel has IPv6, it MUST drop every IPv6 packet from the guests' bridge, to the host and forwarded alike. These rules MUST sit in chains of the host kit's own, reached before any rule libvirt or UFW installs and kept first across a restart of libvirt and a reload of UFW; host preparation MUST NOT leave in place a rule accepting all traffic from the guests' bridge to the host. Connections the host opens to a guest and DNATed buyer connections, from public or private addresses, are unaffected.

#### Scenario: A guest reaches a service on its host

- **WHEN** a guest connects to a port on its host other than DHCP or DNS
- **THEN** the connection is dropped

#### Scenario: A guest whose filter waits for its next start sends IPv6

- **GIVEN** a host whose `default` network carries IPv6, and a running guest whose `clean-traffic` filter waits for its next start
- **WHEN** the guest sends IPv6 to a port on its host or to an address beyond it
- **THEN** the packets are dropped

#### Scenario: A guest reaches the cloud metadata address

- **WHEN** a guest connects to `169.254.169.254`
- **THEN** the connection is dropped

#### Scenario: A seller lists a private destination

- **WHEN** `guest_allowed_private_destinations` lists a private address and a guest connects to it
- **THEN** the connection is forwarded, while other private addresses stay dropped

#### Scenario: A buyer reaches their guest

- **WHEN** a buyer connects to their guest's forwarded or relayed port
- **THEN** the connection reaches the guest, and the host's own SSH into the guest still works

#### Scenario: A buyer connects from a private address

- **WHEN** a buyer whose address is in a private range connects directly to their guest's forwarded port
- **THEN** the connection is established and the guest's replies reach the buyer

#### Scenario: The host's firewall rules are reloaded

- **GIVEN** a prepared host whose UFW is enabled
- **WHEN** libvirt is restarted and UFW is reloaded
- **THEN** a guest still reaches DHCP and DNS on its host, and still cannot reach another host port or an unlisted private destination

### Requirement: VM host preparation converges running guests

VM host preparation MUST isolate the bridge port of every running guest without interrupting its link, MUST apply the `clean-traffic` filter to it live where libvirt accepts that and otherwise at the guest's next start, and MUST write both into the guest's saved definition so that a restart or a host reboot keeps them. It MUST report, for each running guest by name, whether its port is isolated, whether its filter applied live or waits for its next start, whether its saved definition carries both, and the reason for any step that failed, and MUST name every running guest it could not converge.

#### Scenario: A host prepared before isolation is prepared again

- **GIVEN** a host running guests created with ports that are not isolated
- **WHEN** VM host preparation runs on it
- **THEN** every running guest's port is isolated without its buyer's session being interrupted, and its saved definition carries the isolation and the filter

#### Scenario: A guest cannot be converged

- **WHEN** host preparation cannot isolate a running guest's port
- **THEN** it reports the guest by name

#### Scenario: libvirt refuses a live filter

- **WHEN** host preparation converges a running guest whose filter libvirt will not apply live
- **THEN** the guest's port is isolated, its saved definition carries the filter for its next start, and the report says the filter waits for that start

#### Scenario: A host lacks a prerequisite of isolation

- **WHEN** VM host preparation runs on a host whose virt-install is older than 3.0 and which lacks `ebtables`
- **THEN** it fails before installing the guest policy, naming both

### Requirement: A real playbook failure is classified from Ansible's own result records

The Ansible executor MUST enable, for every playbook it runs, a callback that records each failed or unreachable task — its host, play, role, task, task tags, module, return code, message and output, and whether the failure was ignored or rescued — to an owner-only file, whatever Ansible configuration an operator names. The runner MUST read the records once the process ends, hand them to the executor with the run's result or failure, and remove the file itself when the run ends, whether it succeeds, fails, times out or is cancelled; the executor MUST classify from the records it is handed, never from the file. It MUST classify a failed run, in order, as the runner's `timed_out` or `cancelled`; else from the last failure neither ignored nor rescued as `unreachable`, `authentication_refused` (an unreachable host refusing SSH authentication) or `task_failed`, a `task_failed` refined by its domain's codec; else, with no record, as `playbook_error`. The executor MUST report the class as the failure's `code`, a message naming the host, the task and the failure, and redacted `details`.

#### Scenario: A real task fails

- **WHEN** a real playbook run fails on a task that neither ignores nor rescues the failure
- **THEN** the job's failure is classified from that task's record, naming its host and task, and the run's record file no longer exists

#### Scenario: A host stops answering mid-run

- **WHEN** a playbook's host becomes unreachable after the job's execution started
- **THEN** the job fails with `unreachable` and is retried under the retry policy

#### Scenario: A host refuses the login

- **WHEN** a playbook's host refuses SSH authentication
- **THEN** the job fails with `authentication_refused` and is not retried

#### Scenario: An operator's Ansible configuration names another stdout callback

- **WHEN** an operator's own Ansible configuration names another stdout callback and a task fails
- **THEN** the failure is classified from the recorded task as it would be under the service's configuration

#### Scenario: A playbook fails before any task

- **WHEN** a playbook exits non-zero having recorded no failed task
- **THEN** the job fails with `playbook_error`, its exit code in the details, and is not retried

#### Scenario: A playbook times out

- **WHEN** a playbook runs past `ansible_timeout_seconds`
- **THEN** the job fails with `timed_out` and is retried under the retry policy

### Requirement: A domain classifies its own failures from the failure record

A domain's codec MUST classify a `task_failed` failure from its record, deciding its class and whether it is retryable, and a role MUST declare a domain class by tagging the task that can raise it. The bare-metal codec MUST classify a failure of the bounded-cleanup helper's tasks as `cleanup_refused`, retryable. The VM codec MUST classify `vm_not_found`, `vm_image_locked` and `vm_address_unknown` from the failing task's message, none retryable. A mock rule MUST be able to carry a failure record, classified through the same codec.

#### Scenario: Bounded cleanup refuses a foreign descendant

- **WHEN** a reclaim's bounded cleanup refuses a descendant owned by another UID
- **THEN** the reclaim job's attempt fails with `cleanup_refused`, naming the host and task, and a retry is scheduled

#### Scenario: A VM's domain is missing

- **WHEN** a VM job's task fails reporting that the domain is not found
- **THEN** the job fails with `vm_not_found` and is not retried

#### Scenario: A mocked failure carries a record

- **WHEN** a mock rule fails a bare-metal reclaim with a record naming a tagged helper task
- **THEN** the job fails with `cleanup_refused` as a real run's would

### Requirement: A job keeps its structured failure beside its error

The job authority MUST keep the latest failed attempt's `code`, `message`, `retryable` and redacted `details` on the job, beside its `error` text, which MUST carry the classified message. A job the engine refuses before any executor runs MUST carry `not_dispatchable`; a job whose codec refuses its preparation, `configuration_refused`; an unanticipated failure, `internal_error`; none of them retried.

#### Scenario: A reclaim exhausts its retries

- **WHEN** a reclaim job fails with `cleanup_refused` on its last attempt
- **THEN** the job is `failed`, its structured failure carries `cleanup_refused` and its details, and its `error` names the host, the task and the refusal

#### Scenario: A job names an unregistered host

- **WHEN** a job names a host with no record
- **THEN** it fails with `not_dispatchable` and is not retried

### Requirement: Operator-configured non-retryable substrings are matched against the failure record

A failure whose recorded task message or output, or whose classified message, contains one of `additional_non_retryable_errors` MUST NOT be retried, whatever its class.

#### Scenario: An operator marks a message non-retryable

- **WHEN** `additional_non_retryable_errors` holds `"disk quota exceeded"` and a task fails with a message containing it
- **THEN** the job fails without another attempt

### Requirement: Compute provisioning records operator-relevant events

Compute provisioning MUST declare and record these event kinds, each in the transaction of the change it reports:

- `provisioning.lease_release_failed`, `action_required`, keyed on the lease and its release handle, when a lease enters `release_failed` for any reason, carrying the reason, the message and, when one exists, the latest teardown job and its failure class; it is recorded as a prepared event in the site's release-failure transition;
- `provisioning.teardown_attempt_held`, `action_required`, keyed on the job and its retry count, when a teardown job's attempt fails with an operator-repairable class — `cleanup_refused` — and a retry is scheduled;
- `provisioning.job_finished`, keyed on the job, when any job reaches a terminal status, `info` when it succeeded and `warning` otherwise, carrying its status, action, offering mode, duration, failure class and whether it is an operator's job.

#### Scenario: A teardown fails with a refused cleanup

- **WHEN** a lease's reclaim fails with `cleanup_refused` after its retries and the lease enters `release_failed` with `teardown_failed`
- **THEN** one `provisioning.lease_release_failed` event names the lease, its reason and the class `cleanup_refused`

#### Scenario: A lease's teardown times out

- **WHEN** a lease is still `releasing` past `lease_watchdog_grace_period_seconds`
- **THEN** the lease enters `release_failed` with `teardown_timeout` and one `provisioning.lease_release_failed` event is recorded with it

#### Scenario: A stale release failure is refused

- **WHEN** the lease lifecycle observes a failure for a lease an operator has since force-released
- **THEN** the site refuses the transition and no `provisioning.lease_release_failed` event exists

#### Scenario: A refused cleanup is retried

- **WHEN** a reclaim attempt fails with `cleanup_refused` and a retry is scheduled
- **THEN** one `provisioning.teardown_attempt_held` event names the job, the lease, the host, the retry time and the retries left

#### Scenario: A teardown attempt fails with a class that is not repairable

- **WHEN** a teardown attempt fails with `timed_out` and a retry is scheduled
- **THEN** no `provisioning.teardown_attempt_held` event is recorded

#### Scenario: A long job finishes

- **WHEN** a VM create job succeeds after 2832 seconds
- **THEN** one `provisioning.job_finished` event records it as `info` with `duration_seconds` 2832

### Requirement: The provisioning service delivers events to the sinks its routes select

The provisioning service MUST read an `[Events]` section of sinks, routes, per-table retention, the delivery interval, the operator sinks' maximum age and the finally sink, refuse at startup a route or sink the eventing component refuses, and deliver events on a delivery worker of its own with pause and run-cycle controls.

#### Scenario: Held work is routed to a push sink

- **WHEN** `[Events]` routes `severity = 'action_required'` to an Apprise sink and a lease enters `release_failed`
- **THEN** the Apprise sink receives the `provisioning.lease_release_failed` event

#### Scenario: A route names a sink that is not enabled

- **WHEN** a route names a sink `[Events.sinks]` does not enable
- **THEN** the service refuses to start, naming the route and the sink

### Requirement: An administrator reads events and their delivery state

The provisioning service MUST serve, to its administrator, the events it recorded, filtered by kind, severity, subject or related reference, and each consumer destination's delivery state, and MUST let the administrator resume a parked destination.

#### Scenario: An administrator lists a lease's events

- **WHEN** an administrator lists events related to a lease
- **THEN** every recorded event naming that lease is returned in sequence order

#### Scenario: An administrator resumes a parked peer

- **WHEN** an administrator resumes the parked destination of the storefront peer
- **THEN** the lease-end reports it missed whose events are still retained are delivered to it in order, and any older report stays readable through the authenticated lease read

### Requirement: The capacity-released callback is a consumer of the release event

The capacity-released callback MUST be delivered to the owning storefront, for each release the lease lifecycle makes, by a consumer of `site.capacity_released`, retrying with backoff until acknowledged. A release a caller of the site's own release route asks for MUST draw no callback. A callback the storefront refuses outright — answering 400, 404 or 409 — MUST be abandoned to the finally sink and MUST NOT hold back the callbacks after it. A 409 whose body code is `request_in_progress`, the storefront's first attempt at the callback still holding its lease, refuses nothing: the callback MUST stay pending and be retried. A callback recorded while no storefront is configured MUST stay pending until one is. A callback pending when the service is upgraded MUST be delivered after it.

#### Scenario: A callback is pending at upgrade

- **WHEN** a deployment holding an undelivered capacity-released callback is upgraded
- **THEN** the callback is delivered after the upgrade under the same reservation, even when the upgraded service first starts with no storefront configured

#### Scenario: The storefront refuses a callback

- **WHEN** the storefront answers 404 to a capacity-released callback, for a reservation it does not hold, and later releases follow
- **THEN** that callback is abandoned to the finally sink and the later callbacks are delivered

#### Scenario: The storefront still holds the callback's first attempt

- **WHEN** the storefront answers a capacity-released callback with a signed 409 whose body code is `request_in_progress`
- **THEN** the callback stays pending and is delivered on a later cycle

#### Scenario: A release is asked of the site directly

- **WHEN** a caller of the site's release route releases a reservation
- **THEN** the release is recorded and no capacity-released callback is sent

#### Scenario: No storefront is configured

- **WHEN** the lease lifecycle releases a reservation while no storefront URL is configured, and one is configured later
- **THEN** the callback stays pending meanwhile and is delivered once the storefront is configured

### Requirement: Provisioning operations are recognisable when repeated

A relay create MUST name its `relay_id`, and a repeat under a recorded ID MUST be
refused without creating a relay. A grant-key activation MUST name the staged key it
activates, and MUST be refused, activating nothing, when that key is not the one
staged. Host capacity and diagnostics reads MUST key the job they submit by the
request, as the VM job routes do, so a repeat answers the job the first submitted. A
principal rotation whose nonce is already recorded with the same intent MUST be
answered with the applied rotation before the active-principal and intent-expiry
checks. A fulfillment scheduling request whose reservation already holds an assignment
MUST be answered with it before the pool's delivery is checked.

#### Scenario: A relay create is retried after the relay moved

- **WHEN** a relay create applies, its acknowledgement is lost, an operator then
  changes the relay's endpoint, and the create's exact retry arrives
- **THEN** the service refuses the retry under the recorded relay ID and creates no
  second relay

#### Scenario: An activation is retried after a later staging

- **WHEN** an activation of staged key K1 applies, its acknowledgement is lost, the
  operator stages key K2, and the activation's exact retry arrives
- **THEN** K2 stays staged and is not activated

#### Scenario: A provisioning rotation is retried after its intent expired

- **WHEN** a provisioning principal rotation applies, its acknowledgement is lost,
  and its exact retry arrives after the intent's expiry
- **THEN** the service answers the applied rotation and does not refuse the retry

#### Scenario: A host capacity check is retried

- **WHEN** a host capacity check's exact retry arrives after the first submitted its
  job
- **THEN** the service answers that job and submits no second one

### Requirement: A storefront hears from its site only through steps a pause holds

Compute provisioning MUST send to a storefront only through its event delivery worker's consumers. A command or lease-watchdog cycle that records a lease-end or capacity-released event MUST, while event delivery is not paused, run the storefront consumers' delivery cycles for it before returning; a delivery that fails there MUST be logged, MUST NOT fail the command or cycle, and MUST be retried on the worker's timer. While event delivery is paused the event MUST stay recorded for the worker, and `POST /api/v1/system/event-delivery/run-cycle` MUST run its delivery attempt. A pause MUST hold every inline delivery that starts after the pause is acknowledged; an inline delivery already under way when the pause lands MAY still complete, and the worker's gate MAY count its timer cycles only. The capacity-reservation watchdog, which records a hold's expiry, MUST hold its timer at a gate while paused and MUST offer, through route contracts the provisioning client binds, a pause, a resume and one cycle that runs its production cycle, answering whether it is paused and at its gate, as the lease watchdog does.

#### Scenario: A terminate while event delivery is paused

- **GIVEN** event delivery paused, and the storefront reachable and accepting reports
- **WHEN** the administrator terminates a lease
- **THEN** the lease's end is recorded and its signed report is not sent to the storefront
- **AND** one event-delivery cycle sends it, with its original identity and instant

#### Scenario: A stepped watchdog cycle while event delivery is paused

- **GIVEN** event delivery and the lease watchdog paused, a lease past its end, and the storefront reachable and accepting reports
- **WHEN** one lease-watchdog cycle is stepped
- **THEN** the lease's end and release are recorded and neither event reaches the storefront until event delivery is stepped

#### Scenario: Unpaused delivery is unchanged

- **GIVEN** the storefront reachable and accepting reports
- **WHEN** event delivery is running and a command records a lease's end
- **THEN** the report is delivered before the command returns, as before

#### Scenario: The capacity-reservation watchdog is held

- **GIVEN** the capacity-reservation watchdog paused and at its gate, and a hold past its expiry
- **WHEN** no cycle is stepped
- **THEN** the watchdog records no expiry
- **AND** one stepped cycle expires the hold and records its event for delivery

### Requirement: The lease watchdog releases a lease the site reports due

The lease watchdog MUST act on the site's due read. Every transition the lease lifecycle makes out of `leased` for a lease it read as due — releasing it directly where nothing was dispatched, recording a release failure, or beginning to release it — MUST pass what the due read observed of the lease through the site authority port, and MUST be made before any provider effect of that transition. A lease whose transition the site refuses MUST be left untouched for a later cycle. A lease claimed at its activation deadline MUST follow the same release lifecycle and release guard as a lease claimed at its end, with provider calls outside the ledger's transactions. An activation deadline MUST NOT end a lease whose activation is recorded.

#### Scenario: A storefront stops before delivery

- **WHEN** an unactivated lease with nothing dispatched passes its activation deadline and the watchdog's release succeeds
- **THEN** the lease is released through the ordinary guarded path, needing neither a storefront nor a payment service to do so

#### Scenario: A storefront stops after activation

- **WHEN** an activated lease passes its activation deadline with its lease end still ahead
- **THEN** the watchdog does not release it

#### Scenario: A create is in flight at the deadline

- **WHEN** a lease is claimed at its activation deadline while its create operation is still in flight
- **THEN** the lifecycle adopts the create's result and completes teardown, and capacity is not freed ahead of proven release

#### Scenario: Activation lands between the due read and the release

- **WHEN** the watchdog reads an unactivated lease as due at its deadline, and the lease is activated before the lifecycle releases it
- **THEN** the site refuses the transition, no report or provider call is made, and the lease runs to its end

### Requirement: An activation lapse is reported as an intended lease end

The lease lifecycle MUST build the end context of a lease it claimed from what the due read observed: where the activation deadline made the lease due, the `lease_ended` report MUST state the activation-lapse cause, that deadline as its claimed deadline, and the phase naming the activation deadline; where the lease end made it due, it MUST state `expiry`, the end and phase `lease`. Where the deadline and the end are the same instant, the end MUST be reported. The report MUST state an intended end, as every `lease_ended` report does, and MUST NOT authorize a payment effect or be a prerequisite of the seller's `delivery_end` filing. A release failure recorded after a lapse claim MUST keep the lapse's phase under cause `release_failed`, and a failure recorded straight from `leased` MUST follow the lapse's own report, recorded in the same transaction, never stand in its place.

#### Scenario: The watchdog claims an activation lapse

- **WHEN** the watchdog's claim of an unactivated lease at its activation deadline succeeds
- **THEN** the site records one `lease_ended` report carrying the lapse's cause, the deadline and its phase
- **AND** capacity return is still reported separately, once release is proven

#### Scenario: The release fails at the claim

- **WHEN** the watchdog claims an unactivated lease at its activation deadline and the release decision is `UNRELEASABLE`
- **THEN** the site records the lapse's report, then a report with the lapse's phase under cause `release_failed`, and the lease is `release_failed`

#### Scenario: Deadline and end coincide

- **WHEN** an unactivated lease's activation deadline and its lease end are the same instant and the watchdog claims it
- **THEN** the report states `expiry` and phase `lease`

#### Scenario: No report has reached the storefront

- **WHEN** a deal misses its delivery deadline and no `lease_ended` report has reached its storefront
- **THEN** nothing the site provides makes the seller's `delivery_end` filing wait for one

## Evidence

- Bare-metal obligation servicing resolved from the accepted Agreement: `domains/bare_metal/storefront/tests/test_obligation_servicing.py` and `test_app_composition.py`.
- VM and bare-metal allocation executor metadata: `provisioning/compute/service/tests/integration/test_leases_api.py` and `test_bare_metal_leases_api.py`.
- Multidimensional scheduling eligibility, including secondary-dimension rejection and GPU-only requests: `provisioning/compute/service/tests/integration/test_scheduling_composition.py`.
- Persisted asynchronous job lifecycle and polling: `provisioning/compute/service/tests/integration/test_vms_api.py`.
- Executor-specific release, failed-release capacity retention, retry, and force release: `provisioning/compute/service/tests/integration/test_bare_metal_leases_api.py`, `test_leases_api.py`, and `test_ledger_lease_lifecycle.py`.
- Adapter composition and generic import boundaries: `provisioning/compute/service/tests/unit/test_authority_composition.py`, `test_route_table_composition.py`, and `test_import_boundaries.py`.
- VM sizing precedence (committed reservation, pool default, unset), relay access-path selection, and teardown from the lease: `domains/vms/provisioning/adapter/tests/unit/test_vm_fulfillment_plan.py` (`TestSizingPrecedence`, `TestRelayAccessPath`, `TestTeardown`); the delivered credentials and endpoint: `provisioning/compute/service/tests/integration/test_fulfillment_api.py::TestStatusAndResultQueries`.
- Relay administration, token confidentiality, rebinding, and definition-document reconciliation: `provisioning/compute/tests/integration/test_relay_administration.py`, `test_relay_port_allocator.py`, and `test_relay_port_leases.py`, over the family's own schema; VM's pool configuration's relay reference, `domains/vms/provisioning/adapter/tests/integration/test_relay_pool_configuration.py`; through the canonical client, `provisioning/compute/service/tests/integration/test_relays_api.py`; the service's importer, `provisioning/compute/service/tests/integration/test_definition_document_digest.py` and `test_definition_document_restart_safety.py`.
- Relay ports held through fulfillment convergence, including a failed creation, and the reservation-released predicate reconciliation is given: `provisioning/compute/service/tests/integration/test_fulfillment_convergence.py`; their return with a reservation's capacity: `provisioning/compute/tests/integration/test_release.py` and `kit/site/tests/integration/test_ledger.py`.
- Host writes declaring no capacity — an INI import, a host definitions document applied at startup and through its import route, placed and unplaced, an inventory line carrying `gpus=` and `gpu_model=`, a host created and updated through the host API, and an operator's declaration surviving a re-import: `provisioning/compute/service/tests/integration/test_host_writes_declare_no_capacity_api.py` and `test_capacity_api.py`.
- Host definitions documents — structural validation: `provisioning/compute/tests/unit/test_host_definitions.py`; stored-state evaluation, whole-entry replacement, codec-normalized equality, retention, the export and its round trip, and an import meeting a concurrent registration: `provisioning/compute/tests/integration/test_host_definitions.py`; the import and export routes through the typed client, a refused hook move, validate-only, and a quoted SSH port: `provisioning/compute/service/tests/integration/test_host_definitions_api.py`; the startup import, its order, a missing or refused document, the first document on a site with registered hosts, and a bare-metal pool binding: `provisioning/compute/service/tests/integration/test_host_definitions_startup.py`; the `hosts` digest kind: `provisioning/compute/service/tests/integration/test_definition_document_digest.py`; the retired inventory settings: `provisioning/compute/service/tests/unit/test_config.py` and `provisioning/compute/service/tests/integration/test_retired_settings_startup.py`; the chart's `definitions.hosts`: `helm/charts/provisioning/tests/test_render.py`.
- A host record describing no hardware — the host models ignoring `gpu_count` and `gpu_model` and serializing neither: `provisioning/compute/contracts/tests/unit/test_contracts.py`; the INI parser ignoring `gpus=` and `gpu_model=`: `provisioning/compute/ansible/tests/unit/test_inventory.py`; no write recording a GPU field: `provisioning/compute/tests/integration/test_host_authority.py`; a host created and updated with GPU fields through the typed client, its stored row holding no GPU column: `provisioning/compute/service/tests/integration/test_hosts_api.py`.
- A VM job's playbook frozen at preparation, the pool's own or the service's `vm_playbook_path`, for create and teardown, and refused with neither: `domains/vms/provisioning/adapter/tests/unit/test_vm_fulfillment_plan.py`; through the typed client for a pool stating none: `provisioning/compute/service/tests/integration/test_fulfillment_api.py`; an omitted or null pool playbook stored and a blank one refused: `domains/vms/provisioning/adapter/tests/integration/test_ansible_pool_config_handler.py` and `provisioning/compute/service/tests/integration/test_pools_api.py`.
- A bare-metal grant and reclaim carrying the configured playbook, and the codec passing it to the plan: `domains/bare_metal/provisioning/adapter/tests/test_bare_metal_fulfillment_plan.py` and `test_bare_metal_codec.py`; through the composed service: `provisioning/compute/service/tests/integration/test_bare_metal_mock_profile.py`.
- `vm_playbook_path` resolution and refusal of the retired `playbook_path` in a profile and the environment layer: `provisioning/compute/service/tests/unit/test_config.py` and `test_worker.py`; through the app's lifespan: `provisioning/compute/service/tests/integration/test_retired_settings_startup.py`; the chart's renamed value and refused key: `helm/charts/provisioning/tests/test_render.py`.

`PhysicalSettlementScheduler` and fulfillment-provider coordination are durable, not process-local: scheduling, acceptance, and dispatch state live in the fulfillment aggregate (see `openspec/specs/fulfillment/spec.md#durable-settlement-persistence`), and a dedicated periodic worker recovers in-flight provider operations after a crash or restart (see `openspec/specs/fulfillment/spec.md#fulfillment-convergence-worker` and `docs/development/ARCHITECTURE.md#recovery-workers`). This is a database-wide SQLite writer guarantee, not a distributed multi-replica protocol.

## Capacity settlement lifecycle

Physical provisioning distinguishes **Capacity Reservation → Capacity Settlement Assignment → Physical Settlement → Provisioned Resource / Active Workload**. Generic scheduling chooses an eligible Settlement Resource. Physical Settlement is provider-specific execution on that assigned resource. Provider-specific reachability, credentials, topology, and execution failures remain downstream of generic scheduling eligibility.

Scheduling uses deterministic round-robin through a replaceable policy interface. Generic policy and orchestration code use resource kind, a per-dimension quantity map (`dimensions`/`available`, checked against every requested dimension), pool identity, and opaque attributes and do not import market-specific executor persistence models.

## Relationship to fulfillment

The [fulfillment specification](../fulfillment/spec.md) owns provider-neutral settlement requests, settlement-resource scheduling, provider contracts, lifecycle identifiers, and versioned provider envelopes. This specification begins at compute-service composition and concrete executor/provider dispatch.

The compute provisioner may compose both a fulfillment-provider registry and an executor registry, but they remain distinct namespaces. Scheduling selects a `SettlementResource`; provider execution acts on that resource; executor dispatch performs domain-specific infrastructure actions. No one registration implicitly selects another.

Generic compute service modules may import `market_fulfillment`. `market_fulfillment` must not import the deployed compute service or VM/bare-metal adapters.
