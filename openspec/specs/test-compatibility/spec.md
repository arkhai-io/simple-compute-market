# Testing and Compatibility Specification

## Purpose

Define test-level ownership, shared contract fixtures, deterministic e2e staging, and client rollout behavior.

## Requirements

### Requirement: Layered behavioral verification
Unit, integration, smoke, and end-to-end tests MUST each defend the narrowest observable contract appropriate to their level and MUST NOT rely on e2e alone for component behavior.

#### Scenario: Service API behavior changes
- **WHEN** an operation of a service's specification changes
- **THEN** focused unit/integration coverage pins the route behavior and e2e verifies only the cross-service flow

### Requirement: Shared contract fixtures
Cross-language or cross-package implementations of the same protocol MUST consume canonical fixtures that encode observable requests, responses, and state transitions.

#### Scenario: API-credit middleware port changes
- **WHEN** Python, TypeScript, or Rust middleware behavior is updated
- **THEN** each implementation reproduces the shared conformance session

### Requirement: Dependency-aware e2e stages
The end-to-end stage that violates an observable contract MUST fail; downstream stages MUST explicitly declare consumed prior state and skip with the exact missing state field rather than failing for an unrelated symptom.

#### Scenario: Required deal state is absent
- **WHEN** a downstream stage lacks a prerequisite produced by an earlier stage
- **THEN** the skip reason names the missing `DealState` field

### Requirement: Exact e2e state dependencies
Every staged e2e state field MUST use one exact producer/consumer name, and every field introduced for downstream behavior MUST have at least one explicit `require_state` consumer.

#### Scenario: Test author adds staged state
- **WHEN** a test adds a field to `DealState`
- **THEN** a downstream stage consumes that exact attribute name and coverage verifies the transition

### Requirement: Buyer profile compatibility is deterministic across domains

Focused tests MUST exercise versioned profile creation/import/selection/update/rotation/retirement/deletion, every exact credential provider, strict ownership and permissions, malformed and interrupted stores, missing secrets, principal mismatch, duplicate profile/principal, rotation overlap, run and binding blockers, and coordinated multi-run migration rollback.

The VM and API-credit plugins MUST run against the same selected-primary and retained-recovery matrix. Secret canaries MUST be absent from JSONL, TOML, stdout/stderr, exception and object reprs, Compose/Helm renders, ConfigMaps, images, wheels, and evidence.

#### Scenario: One plugin attempts legacy fallback

- **WHEN** an installed buyer plugin lacks the resolved-identity injection contract or reads direct identity configuration
- **THEN** conformance fails before the plugin performs discovery or an authenticated effect

#### Scenario: A migration candidate fails after an earlier replacement

- **WHEN** coordinated profile/run-log migration cannot validate or replace every candidate
- **THEN** tests observe complete profile and run-log restoration, no partial activation, and an actionable unresolved-manifest failure

### Requirement: Multi-domain storefront selection has focused compatibility coverage

Deterministic focused tests MUST cover frozen registry validation, immutable listing/thread binding, publication mode enforcement, domain-envelope matching, selected-site routing, settlement/fulfillment contexts, restart recovery, result decoding, and teardown under both VM and bare-metal contracts. Duplicate, missing, unknown, unsupported, mismatched, and cross-swapped modes/identities/versions MUST fail before an unselected policy, persistence mutation, capacity call, provider call, or decoder runs.

#### Scenario: One and two registrations use the same shell

- **WHEN** focused composition builds the shared shell with one explicit registration and with VM plus bare-metal registrations
- **THEN** both use the same registry, application builder, repository bindings, publication-source construction, and lifecycle carriers, with no default registration and no singleton

#### Scenario: Unknown binding is injected at a lifecycle boundary

- **WHEN** publication, opening, continuation, settlement, fulfillment, result, recovery, or teardown receives an unknown or mismatched binding
- **THEN** the owning boundary rejects it and its mutation/network spies remain untouched

#### Scenario: Installed-artifact deployment is inspected

- **WHEN** clean staged wheels render the combined image, Compose, and Helm configuration
- **THEN** both enabled contributions are discoverable, disabled domains leave no wait/source path, and signer/provider/SSH/private-result canaries are absent from public artifacts

#### Scenario: Full live proof is requested

- **WHEN** evidence is requested that one storefront process completes a VM deal and a bare-metal deal, while each storefront executable mounts its own routes and builds its services for one registration
- **THEN** that evidence is reported as blocked on a storefront process that serves a second registration
- **AND** a second registration held in the registry, deals completed by separate storefront processes, and a faked publication, fulfillment, teardown, or capacity restoration are none of them recorded as that proof

### Requirement: Per-domain end-to-end deal path

Every market domain intended for deployment MUST have an end-to-end scenario
proving discovery, negotiation, settlement, delivery, and domain-defined
teardown against running services. Scenarios MUST use the shared
domain-neutral state, profile/config, event-order, and client helpers rather
than copying a VM scenario or interpreting another domain's listing,
fulfillment result, private authority state, or teardown carrier.

#### Scenario: A domain is deployed

- **WHEN** a market domain is intended for deployment
- **THEN** its release-qualified scenario observes one complete deal through the ordinary public buyer and seller boundaries

#### Scenario: Another domain needs a deal path

- **WHEN** its listing, result, or teardown semantics differ from VM
- **THEN** the scenario supplies domain codecs and assertions to shared helpers without adding a domain guess, default route, or copied orchestration

#### Scenario: An external authority is unavailable

- **WHEN** a live seller, site/provisioning authority, chain, payments authority, credential, or real access target required by the selected scenario is absent
- **THEN** that exact live assertion remains blocked or unavailable and static composition is not reported as end-to-end success

### Requirement: Payment evidence is attributed at its owning boundary

Credential-free SCM tests MUST prove generated wire contracts, JCS hashes, mandate policy, signed-receipt rejection, exact Agreement and settlement-data persistence, selected-mechanism dispatch, retryable pending, and idempotent domain delivery through deterministic ports. They MUST NOT claim live ledger or provider behavior, which remains producer-owned evidence.

#### Scenario: Local payment smoke uses controlled collaborators

- **WHEN** a local VM smoke drives pending to provisioning to ready with controlled HTTP and delivery
- **THEN** its evidence establishes SCM receipt gating and one delivery, not live payment-service or hardware acceptance

#### Scenario: API-credit payment is retried

- **WHEN** seller progress is nonterminal after an issuance acknowledgement is lost
- **THEN** focused domain tests use the same transaction and grant identity and assert no duplicate balance or quota mutation

### Requirement: External payment qualification names its target

External qualification MUST identify the actual payments target and consumer revision and check readiness before mutations. Unavailable external prerequisites MUST report blocked/unrun; a configured lane missing required settings, or a lane-owned payments target failing readiness, MUST fail setup by name before scenarios. Neither MUST substitute another mechanism.

#### Scenario: Bare-metal qualification lacks hardware

- **WHEN** a disposable selected-site host is unavailable
- **THEN** local deterministic tests do not claim authenticated access, revocation, or physical teardown

#### Scenario: A configured payments run lacks a buyer credential

- **WHEN** a payments target is configured but the buyer's marketplace credential is not
- **THEN** the payment scenario fails naming the missing setting, before mutations rather than disguising a configured-target setup failure as an unavailable external prerequisite

#### Scenario: A lane-owned payments target is not ready

- **WHEN** a lane's settings mark its payments target as the lane's own and the target, or a storefront's authenticated payments check, is not ready
- **THEN** lane setup or the scenario fails naming the target, rather than reporting a blocked skip

#### Scenario: An external payments target is not ready

- **WHEN** a configured external payments target does not report itself ready
- **THEN** the payment scenario reports a blocked skip naming the target and makes no purchase

### Requirement: Signed receipts in tests come from the kit fixture

A test that needs a signed receipt over its own Agreement MUST sign it through the payments kit's receipt fixture with an injected signer. The fixture ships no key material, and a kit unit test reproduces the published receipt vector byte for byte.

#### Scenario: A storefront test needs a verified receipt

- **WHEN** an integration test settles a payments deal
- **THEN** it builds the receipt with the kit's fixture and a test signer, and the vector test proves the fixture signs what the service signs

### Requirement: A deployable domain's deal runs on every end-to-end run

Every market domain intended for deployment MUST have a complete-deal scenario that runs
on every run of the end-to-end pipeline, against running services using that domain's
ordinary local or test authorities. A domain whose delivery crosses compute provisioning
MUST run provisioning in its mock profile. The scenario MUST hold every storefront loop
it depends on, preview each transition it advances through that loop's or route's dry
run where one exists, and advance it explicitly. That scenario proves the services
compose into a working deal. Mocked delivery MUST NOT be reported as evidence of real
delivery: where a domain's release acceptance requires a real external resource, that
remains a separate protected lane.

#### Scenario: Bare metal runs its deal in the pipeline

- **WHEN** the bare-metal end-to-end lane runs
- **THEN** a whole-host deal completes through discovery, negotiation, Alkahest
  settlement, mock-provisioned delivery, lease expiry, and teardown, observed through
  typed clients, with every dry-run stage VM's deal runs
- **AND** the site releases the Physical Resource's reservation, the storefront receives
  the capacity-released callback, and the next publication pass reopens the listing

#### Scenario: Buyer teardown is repeated

- **WHEN** the bare-metal lane's second deal requests teardown twice
- **THEN** both requests return the same lease release operation and the site releases
  the reservation once

#### Scenario: Real access is required

- **WHEN** release acceptance requires observing real access and its revocation
- **THEN** the mock-provisioned deal does not satisfy it, and the protected lane's
  requirement stands

### Requirement: The canonical compute deal's shared stages are defined once

The compute family's canonical complete deal, settled through Alkahest, MUST take each
stage its lanes run identically from one shared definition, whether the lane delivers
through the provisioning mock profile or through a real host. A lane MUST subclass a
shared stage without replacing its body and MUST supply its differences through
fixtures and a per-domain driver. A lane MAY insert stages of its own; a stage whose
body differs between lanes is not shared.

The stages from fulfillment onwards — convergence to active, settlement readiness, the
lease record, the lease's ending and teardown completion — MUST be keyed on the deal's
settlement reference, which an earlier stage writes, rather than on an Alkahest escrow, so
the buyer purchase settled through `arkhai.payments.v1` runs the same definitions. How a
lease ends is not shared across endings: the lease-watchdog expiry and the teardown
dispatch it starts are shared by every scenario whose lease ends by expiry, and a
scenario whose lease ends another way, such as by the buyer's teardown, runs its own
ending stage, which ends in the state teardown completion starts from. A shared stage
from fulfillment onwards MUST read each input it checks from state an earlier stage
wrote independently of the lease under check: the expected host from the Alkahest
settlement preview or from the driver's declared host, the Agreement window from
accepted terms, and the teardown's fulfillment from whichever ending ran. The
late-settlement-only stage additionally checks the submitting stage's recorded
settlement instant; paid purchases do not supply that input. Every shared lease
check MUST compare activation against both ends of the independently supplied
Agreement window, allowing its documented clock tolerance at the start.

A shared stage MUST NOT depend on the mock profile. Holding a provisioning job before
its result, releasing it, and evaluating a mock rule are mock gates: they are stages of
their own, run only by lanes that deliver through the mock profile, and are supplied by
a driver part that only mock drivers implement. A stage that would call a gate is split
at the gate, and its gate-free part stays shared.

#### Scenario: A shared stage changes

- **WHEN** a shared stage's preview, advance, or assertion changes
- **THEN** every compute lane that runs the canonical deal runs the changed stage without
  a per-domain edit

#### Scenario: A domain's part of a shared stage

- **WHEN** a shared stage needs supply seeding, provision terms, the lease view,
  settlement-preview expectations, the settlement's dispatch, result and access
  assertions, or the claim that re-reserves released supply and its release
- **THEN** the domain's driver supplies it and the stage's body is unchanged

#### Scenario: A mock lane holds a job

- **WHEN** a lane that delivers through the mock profile holds its create or teardown
  job before the result, or evaluates the mock rule for it
- **THEN** it does so in a mock-only stage, through its driver's mock-gate part, between
  the shared stages it surrounds

#### Scenario: The preflight before settlement fails

- **WHEN** the lane's last stage before settlement — the mock rule's evaluation in a
  mock lane, the check of the previewed host in a real lane — fails
- **THEN** the shared settlement stage skips and submits nothing

#### Scenario: A real lane runs the canonical deal

- **WHEN** a lane delivers through a real host
- **THEN** it runs every shared stage, none of which calls a mock gate, and its driver
  implements no mock-gate part

#### Scenario: A buyer purchase reaches fulfillment

- **WHEN** a compute buyer purchase settled through `arkhai.payments.v1` has dispatched
  its fulfillment
- **THEN** it runs the shared stages from fulfillment onwards, keyed on its settlement
  reference, and keeps its own stages before fulfillment; its lease's ending is the
  shared expiry stages when the lease ends by expiry, as the VM purchase's does, and a
  stage of its own when it ends by the buyer's teardown, as the bare-metal purchase's
  does
- **AND** the lease record's host is checked against its driver's declared host, and
  teardown completion advances the fulfillment its ending reported, so each shared
  stage's body is the Alkahest set's

#### Scenario: A deal outside the canonical deal

- **WHEN** a compute scenario settles another way before fulfillment, or a domain outside
  the compute family runs a complete deal
- **THEN** it keeps its own stages up to fulfillment, and a domain outside the compute
  family keeps all of its own stages

#### Scenario: A compute domain differs in negotiation

- **WHEN** a compute domain would need its own negotiation stage
- **THEN** the difference is resolved in its storefront composition, not in the stage

### Requirement: Each domain runs in its own lane

The end-to-end pipeline MUST run each market domain's scenarios in a lane of its own, as
a pipeline job separate from every other domain's lane, so a failure in one domain's
lane cannot hide or stand in for another's evidence. Each lane MUST build the images its
own stack runs and compose only its own services, including every registry its
scenarios read.

#### Scenario: The pipeline runs

- **WHEN** the end-to-end pipeline runs
- **THEN** the VM, bare-metal, and API-credit lanes each build their own stack's images
  and run their own stack and scenarios, in parallel
- **AND** the VM lane's stack does not include the API-credit services

#### Scenario: A scenario reads a registry of another schema

- **WHEN** a lane's scenario discovers across registries of more than one schema
- **THEN** the lane deploys each of those registries in its own stack, and the scenario
  reads them from that lane's settings

#### Scenario: A compute lane provisions through the mock profile

- **WHEN** a compute lane runs
- **THEN** its provisioning services run their mock profile because the run selects mock
  provisioning, not because the lane's local overlay or stack hard-codes it
- **AND** no storefront in the lane carries a provisioning mode

### Requirement: Bare-metal storefront restart recovery is proven at integration level

Bare-metal storefront restart recovery MUST be proven by integration tests that rebuild
the production application over the same database. After a rebuild following settlement
commit or teardown acceptance, the buyer MUST retrieve the same operation without a
second obligation, mechanism selection, or physical teardown, and duplicate polling and
result reads MUST be idempotent. The end-to-end lane starts from empty state and does
not restart services.

#### Scenario: Process stops after settlement commit

- **WHEN** the settlement authority committed the recorded operation but the buyer did not receive its response
- **THEN** after the rebuild, resume retrieves the same operation and continues without a second obligation or mechanism selection

#### Scenario: Process stops while the lease is active

- **WHEN** the storefront is rebuilt while a delivered lease is active
- **THEN** repeated status, result, access, and settlement-status reads return what they returned before, with no second reservation or fulfillment start

#### Scenario: Process stops after teardown acceptance

- **WHEN** teardown was accepted before the response was lost
- **THEN** after the rebuild, a repeated teardown returns the same lease release operation and the site releases capacity once

### Requirement: A configured bare-metal payment purchase is qualified end to end

With a ready payments target configured, the bare-metal lane MUST qualify one fixed-term whole-host purchase settled through `arkhai.payments.v1`: discovery, negotiation, payment approval, receipt-gated mock delivery, re-drive of the original run's settlement, the buyer's physical teardown through `market bare-metal end`, and seller refund, with the teardown and the refund as separate operations. Its discovery, purchase, correlation, delivery and teardown steps MUST be the shared buyer-purchase stages, and its re-drive and refund its own inserted stages. In the bare-metal lane the target is the lane's payments double, whose result is never hosted-ledger evidence. Mock access is evidence of composition, never of real SSH access or revocation. The scenario MUST leave no payment hold, allocated host, mock rule, or held loop behind, whether it passes or fails, except a payment it cannot refund, which it MUST report by its negotiation and transaction together with any host its seller may still deliver for it, and a host whose fulfillment it cannot read or tear down, which it MUST report as a failed cleanup step. Without a configured target, or with an unready external one, it MUST report a named blocked prerequisite; an unready lane-owned target MUST fail setup by name. It MUST never fall back to Alkahest or count an unrun purchase as qualification.

#### Scenario: Bare-metal payment purchase is qualified

- **WHEN** the bare-metal payment scenario runs with a ready configured payments target
- **THEN** the shared purchase stages discover a distinct backed whole-host listing, negotiate
  and approve one hourly payment option with a wallet-free profiled Ed25519 buyer,
  and observe receipt-gated durable mock delivery
- **AND** recovery reads the original run and resolves its retained signer, repeats the
  canonical lifecycle commit for the same negotiation, and requires the original
  transaction, fulfillment identity, and durable result
- **AND** the buyer requests physical teardown through `market bare-metal end`,
  converging mock reclaim, then the pinned seller separately refunds the payment, still
  held, before selected-site capacity release is confirmed

#### Scenario: A stage fails after the payment is approved

- **WHEN** a stage of the bare-metal payment scenario fails after the buyer approved the payment
- **THEN** the scenario's cleanup refunds the deal's payment if it is not already refunded,
  then reads the deal's fulfillment and tears down a host it finds not yet torn down,
  reading the deal's identifiers from the original run when the purchase command failed
- **AND** a host delivered while the refund was being requested is found and torn down,
  and one whose fulfillment cannot be read or torn down is reported as a failed step
- **AND** a refund the seller refuses because the payment is not yet verified, or the
  payments service or storefront is unavailable, is retried for a bounded time, and a
  refund that still fails fails the scenario naming the negotiation and transaction
- **AND** a failed cleanup step is reported without preventing the later ones, and the
  held loops are resumed whatever an earlier step did

#### Scenario: No payments target is configured

- **WHEN** the bare-metal payment scenario runs with no payments target configured, or an unready external one
- **THEN** it reports a named blocked prerequisite and makes no purchase

#### Scenario: The lane's own payments target is unready

- **WHEN** the bare-metal lane's payments double is not ready
- **THEN** lane setup fails naming it, before any purchase

### Requirement: Scenarios hold shared services for the whole module

Every end-to-end scenario module a compute pipeline lane selects MUST hold, for the whole
module, its lane's storefront lifecycle loops, provisioning's fulfillment convergence,
its lease watchdog, its event delivery, its capacity-reservation watchdog, and the
lifecycle loops of every registry the lane runs — the RFQ deadline worker, the
introduction retention sweep and introduction re-encryption; a module the VM lane selects
MUST also hold Alice's storefront loops and Alice's provisioning timers. A lane's
selection is its marker expression, not its directory; a module no lane selects is
outside this rule, and so is a module under `scenarios/core/`, which reaches
only the dev chain and messages no storefront or provisioning service. Each hold MUST be the
lane's hold fixture, built on one shared helper per pause kind, taken before the module's
first stage, waiting until each held loop reports itself paused at its gate, and released
in a finaliser whatever the module's outcome, after the module's other cleanup. A stage
MUST assert a hold and MUST NOT pause or resume a service itself. A stage that needs a
site's report or release to reach its storefront MUST step event delivery, not wait for
it. Source checks MUST refuse a scenario or stage that calls a pause route directly, and
a module this rule covers whose resolved fixtures lack one of its lane's holds. Every
lane that holds MUST use the same mechanism.

#### Scenario: The lane's registries run their loops

- **WHEN** a module a compute pipeline lane selects runs against a lane whose registries
  run the RFQ deadline worker, the introduction retention sweep and re-encryption
- **THEN** each registry's loops report themselves paused at their gate for the whole
  module, and resumed when it ends

#### Scenario: A deal scenario fails part-way

- **WHEN** a VM or bare-metal deal scenario fails in a stage after its storefront's loops
  and the lease watchdog were held
- **THEN** both are resumed when the module ends, and the next module finds them running

#### Scenario: The Helm deal test passes

- **WHEN** the in-cluster deal test completes against a persistent Helm release
- **THEN** the seller storefront's lifecycle loops report running afterwards

#### Scenario: A stage pauses a service

- **WHEN** a scenario module or stage calls a storefront, provisioning or registry pause
  route directly
- **THEN** the source check fails, naming the call

#### Scenario: A compute-lane module omits a hold

- **WHEN** the resolved fixtures of a scenario module a compute pipeline lane selects,
  outside `scenarios/core/`, lack its lane's storefront, fulfillment-convergence,
  lease-watchdog, event-delivery, capacity-reservation-watchdog or registry-loops hold,
  or a module the VM lane selects lacks Alice's storefront or provisioning holds
- **THEN** the source check fails, naming the module and the missing hold

#### Scenario: A release reaches the storefront by a step

- **WHEN** a stage ends a lease at the site and then reads the storefront's release
- **THEN** it steps one event-delivery cycle between the two, and the release is read once

#### Scenario: A module no lane selects

- **WHEN** a scenario module in a compute lane's directory is selected by no pipeline
  lane, such as one run by hand against a real host
- **THEN** the hold check does not require its lane's holds of it

#### Scenario: A lane selects a module outside its directory

- **WHEN** a compute lane's marker expression selects a scenario module outside the lane's
  directory
- **THEN** the hold check requires the lane's holds of it, unless it is a chain-only module
  under `scenarios/core/`, such as the Alkahest escrow codec module the VM lane selects

### Requirement: A real-provisioning VM scenario proves delivery on a real host

A VM scenario MUST exist that runs the canonical compute deal against a provisioning
service outside its mock profile and a real KVM host, and proves what the mock profile
cannot: that the service's VM execution is not mocked; that the create and teardown
jobs ran and succeeded; that the buyer, with the key it negotiated, reaches the VM with
the delivered access as the delivered user and finds the listing shape's vCPU count,
memory within a stated tolerance, and at least its disk; that an unrelated public
key is refused for the delivered user; and that once the lease expires and its
capacity is released the host's VM list no longer names the guest and the delivered
access no longer connects. It makes no claim about the guest's other configured
credentials.

The scenario MUST run under either access mode its target names. Under relay access it
MUST require the delivered address to be the relay's and the port the leased one. In
either mode, between its first deal's access checks and that deal's expiry, it MUST
hold an established session to the first guest while a second deal on the same listing
is created and torn down, and MUST fail if that session ends or stalls beyond a stated
bound; it MUST check the host's connectivity through the provisioning service before
and after each create and teardown; and under relay access it MUST read the relay's
holdings to show the second deal's port released and held by no other lease.

The scenario MUST register the pool, executor host, and capacity declaration it deals
on from its target description, publishing the target's listing shape, and MUST be able
to deal on a shape that declares no GPUs. It MUST keep every worker hold and explicit
advance that exists outside the mock profile, and MUST wait for a real job, found
through its fulfillment's capacity reservation, by reading its state, within a stated
bound, where a mock lane would release a gate. It MUST register the host with the
connection its target describes, replacing the connection of a host an earlier run left
behind, and MUST write nothing to the stack before its target is validated, its VM
execution is found real, and, under relay access, its relay is found enabled with a
token and an active grant key. It MUST NOT submit settlement unless the settlement
preview chose the target host. When it fails after a fulfillment is dispatched and
before its own teardown completes, it MUST truncate each of its live deals' leases so
the provisioning service tears the guests down, and MUST fail naming the fulfillment,
reservation, jobs, guest, and host where removal is not confirmed; it MUST NOT release
reservations beyond its own. It MUST generate the buyer's key for the run and MUST trust
the guest's host key on first use for the run only, failing if a later connection in the
run presents another. It belongs to no default lane and MUST skip, naming the profile
it needs, when its target names no VM host.

#### Scenario: A real deal is delivered

- **WHEN** the scenario runs with a target describing a prepared KVM host
- **THEN** the create job runs on that host, the fulfillment reaches `active`, and the
  buyer's connection with the delivered access shows the delivered user, the listing
  shape's vCPU count, memory within tolerance, and at least its disk

#### Scenario: A relayed deal is delivered

- **WHEN** the target describes the host with relay access
- **THEN** the delivered access names the relay's address and the port leased for the
  guest, and connects

#### Scenario: A session survives a second deal

- **WHEN** a session to the first guest is open while a second deal's guest is created
  and then torn down
- **THEN** the session stays established throughout, the second guest is reached at its
  own port, and its port is shown released afterwards

#### Scenario: An unrelated key is refused

- **WHEN** the scenario connects to the delivered VM as the delivered user with a public
  key it did not negotiate
- **THEN** the connection is refused

#### Scenario: Teardown removes the VM and its access

- **WHEN** the lease is expired and the watchdog and convergence cycles are advanced
  until its capacity is released
- **THEN** the teardown job has succeeded, a VM list job on the host succeeds without
  naming the guest the create job reported, and the delivered access fails to connect
  within the stated bound

#### Scenario: The run fails with a guest on the host

- **WHEN** a stage fails after a fulfillment is dispatched and before the scenario's
  own teardown of it completes
- **THEN** the scenario truncates that deal's lease so the provisioning service tears
  the guest down, and fails naming the fulfillment, reservation, jobs, guest, and host
  where it cannot confirm the guest's removal

#### Scenario: The settlement preview chooses another host

- **WHEN** the settlement preview chooses a host other than the target's
- **THEN** the scenario does not submit settlement

#### Scenario: The service's VM execution is mocked

- **WHEN** the provisioning service reports no VM executor, or reports it mocked
- **THEN** the scenario fails at its first check, before any registration or deal
  mutation, rather than reporting mock delivery as real

#### Scenario: No target is present

- **WHEN** the run does not select the target profile, its file is absent, or it names
  no VM host
- **THEN** the scenario skips with a message naming the profile and file it needs,
  having written nothing to the stack

### Requirement: A real-provisioning target is a typed, versioned settings section

The real-provisioning scenarios' target MUST be read from a versioned settings section
loaded from a profile file the repository ignores, beside a committed example whose
values are visibly fictitious. The section MUST be validated before any stage runs: a
missing or misspelled field MUST fail naming the field, an unknown version MUST be
refused, and a field that does not belong to a host's domain or access mode MUST be
refused. Version 2 describes a list of hosts, at most one per domain, each with its
domain, its identity, the connection the provisioning service reaches it at (address,
user, port, and the path at which the service reads its key), its access — a relay
named by its identifier, or direct access with a tenant address — and the capacity it
sells; a VM host also states the listing shape its scenario publishes, which MUST fit
twice within its capacity, and a bare-metal host its physical machine identity and its
SSH host public key. A relay named by a host is resolved in the provisioning service
that host's scenario runs against. The section MUST NOT carry the private key the
provisioning service reaches hosts with, nor any relay token or key.

A VM target MAY name its capacity declaration through `resource_id`. The real
VM deal, purchase, qualification and reapply scenarios MUST use that identifier
for registration, listing adoption and capacity checks. Omitted, it MUST retain
`compute-e2e-real-001`. Each real VM purchase MUST refresh its site projections
before discovery, including with background lifecycle loops held, so host
diagnostics do not age out its source confirmation. Before a real purchase
approves payment, its region query MUST select its intended listing alone; an
empty, different or ambiguous result MUST refuse the purchase. Selecting a declaration MUST NOT bypass the site's
single-declaration-per-host invariant.

A bare-metal target MAY name its existing pool and capacity declaration through
`pool_id` and `resource_id`. When stated, the real deal, purchase, cleanup
qualification and reapply scenarios MUST reconcile those identifiers. Omitted,
they MUST retain their default scenario identifiers. Selecting an existing
declaration MUST NOT bypass refusal of another declaration for the same host or
physical machine.

#### Scenario: Qualification adopts a registered bare-metal declaration

- **WHEN** the target names the pool and resource already declared for its machine
- **THEN** registration reconciles that resource rather than creating another
  declaration, and reapply reports the selected resource
- **AND** a different declaration for the same host or physical machine is refused

#### Scenario: A field is misspelled

- **WHEN** the target section names a field the model does not define, or omits one it
  requires
- **THEN** the scenario fails before its first stage, naming the field

#### Scenario: A newer target reaches an older reader

- **WHEN** the section's version is one the scenario does not know
- **THEN** the scenario refuses it rather than interpreting it

#### Scenario: Relay access is requested under version 1

- **WHEN** a section states version 1, whatever access mode it names
- **THEN** it is refused with a message naming the version 2 profile and how its fields
  map

#### Scenario: A listing shape does not fit twice

- **WHEN** a VM host's listing shape exceeds half its capacity on any dimension
- **THEN** the target is refused, naming the dimension

#### Scenario: Relay access names a tenant address

- **WHEN** a host under relay access states a tenant address, or one under direct access
  names a relay
- **THEN** the target is refused, naming the field

A VM target MAY state its management SSH public key. A VM scenario registering a
host MUST state that pin when supplied. Otherwise it MUST preserve a pin already
stored for the host, and MUST refuse before declaring capacity, naming the field,
when the host holds none. A scenario MUST NOT capture a key the host presents.
A reapply MUST
restate the pin held at registration and verify that the management pins are
retained. A bare-metal scenario MUST state the target's management SSH public key
at registration.

#### Scenario: A VM target with no pin is refused

- **WHEN** a real VM scenario registers a host whose target states no management SSH
  public key and which holds no stored pin
- **THEN** the scenario refuses before declaring capacity, naming
  `ssh_host_public_key`, and captures nothing

#### Scenario: Provisioning registration is reapplied with an existing pin

- **WHEN** a real VM or bare-metal scenario reapplies its host registration
- **THEN** the registered management SSH keys match those from before the reapply

### Requirement: External authority effects retain their evidence owner

Payment-service ledger, hold release/extensions, fees, top-ups, payouts and provider recovery MUST remain the payments service's evidence; cases and outcomes MUST remain the dispute authority's. Deterministic local evidence MUST NOT claim physical hardware effects.

#### Scenario: A deterministic lane passes

- **WHEN** contract qualification passes against local doubles
- **THEN** the report claims no external ledger, adjudication or hardware outcome

### Requirement: A real-provisioning bare-metal scenario proves relay access on a real host

A bare-metal scenario MUST exist that runs the canonical compute deal against a
provisioning service outside its mock profile and a real host reached through a relay,
and proves: that the service's bare-metal execution is not mocked; that the grant and
reclaim jobs ran on the target host and succeeded; that the buyer, with a key generated
for the run and negotiated in the deal, reaches the host as the delivered tenant at the
relay's address and the leased port; that an unrelated key is refused; that after the
lease expires and its capacity is released the delivered access no longer connects and
the relay's holdings show the port released; and that the host's connectivity through
the provisioning service holds before and after the grant and the reclaim. It MUST
register its pool, host, and declaration from its target, MUST write nothing before its
target, its execution, and its relay are checked, MUST NOT submit settlement unless the
settlement preview chose the target host, MUST pin the host's key from its target, MUST
truncate its lease on a failure after dispatch so reclaim runs and name what it cannot
confirm, and belongs to no default lane, skipping when its target names no bare-metal
host.

#### Scenario: A relayed bare-metal deal is delivered

- **WHEN** the scenario runs with a target describing a prepared bare-metal host under
  relay access
- **THEN** the grant job succeeds and the buyer connects as the delivered tenant at the
  relay's address and the leased port, while an unrelated key is refused

#### Scenario: Reclaim ends the relayed access

- **WHEN** the lease is expired and the cycles are advanced until its capacity is
  released
- **THEN** the reclaim job has succeeded, the delivered access no longer connects, and
  the relay's holdings show the lease released

#### Scenario: The service's bare-metal execution is mocked

- **WHEN** the provisioning service reports no bare-metal executor, or reports it mocked
- **THEN** the scenario fails at its first check, before any registration or deal
  mutation

### Requirement: Real-lane SSH access goes through one helper

Every end-to-end scenario that opens SSH to a delivered resource MUST do so through one
shared helper, which offers a key generated for the run, trust on first use for a run or
a pinned host key, a session held open with a liveness check, and the classification of
a refused connection.

#### Scenario: A scenario opens SSH

- **WHEN** any end-to-end scenario connects to a delivered guest or host
- **THEN** it uses the shared helper, and no scenario builds its own SSH command

### Requirement: Arkhai physical qualification uses ordinary buyer settlement

Arkhai real-hardware qualification MUST use the shipped buyer and external payments authority, correlate each signed TEST payment to its physical delivery, and keep buyer credentials separate from operator observations. It MUST report unrun prerequisites and MUST NOT label an unexecuted payment-specific pytest driver passed.

#### Scenario: A real Arkhai rental is qualified

- **WHEN** a configured campaign executes a VM or bare-metal rental using `arkhai.payments.v1`
- **THEN** the buyer negotiates and pays through the shipped client, verifies pinned delivered SSH and the negotiated shape, and observes ordinary teardown, fresh access denial and restored capacity with correlated payment, reservation and job identities

#### Scenario: An operator supplies independent physical observations

- **WHEN** qualification needs host inventory, management continuity or cleanup observations unavailable to the tenant
- **THEN** those observations use a separate operator authority and neither its key nor its management route is available to the ordinary buyer

#### Scenario: A prerequisite or driver is unrun

- **WHEN** a payment, physical target or required observation is missing or a named alternative driver was not executed
- **THEN** qualification records that observation as unproven and does not substitute mock, native component or historical evidence for the missing real lifecycle

#### Scenario: An operator supplements finite host network-policy evidence

- **WHEN** an operator probes the paid deployment's shared host network policy from a separate CPU guest bound to the same pinned guest base, default bridge, virtio NIC, and loaded policy structure
- **THEN** the recorded result is limited to the finite network paths and rules exercised; it does not replace paid-buyer evidence for customer identity, credentials, privilege, grant, GPU work, payment, delivery, teardown, access revocation, or restored capacity, and it does not establish universal network isolation

### Requirement: Equivalent physical proof preserves lifecycle invariants

An alternative payment-specific qualification method MUST retain the original physical acceptance observations: relay and direct VM access, concurrent-deal and management continuity, lease expiry, repeat registration/adoption, bare-metal cleanup and refusal recovery. It MUST recover only its own rentals and preserve relay quarantine and consumed tenant identities.

#### Scenario: Two VM deals share a host

- **WHEN** the second CPU-only VM is created and torn down while the first buyer session is active
- **THEN** the first session and management connection remain usable, both delivered shapes match their agreements, an unrelated key is refused, and ordinary expiry removes each guest and ends access

#### Scenario: Direct access is qualified

- **WHEN** the equivalent VM cycle uses direct access
- **THEN** it runs in a drained controlled pool without exposing host management or rebinding a pool that retains active reservations or relay holdings, and its result is distinguished from external relay acceptance

#### Scenario: Bare-metal cleanup refuses an unsafe descendant

- **WHEN** an ordinary reclaim encounters the nonce-scoped foreign-owned test descendant
- **THEN** capacity remains unavailable, retry and actionable notification are observed, and fixture-only repair permits the same nonterminal job to complete without resetting tenant identity history or bypassing cleanup

#### Scenario: A campaign is repeated

- **WHEN** registrations and listings are reconciled for another qualified cycle
- **THEN** canonical identities are retained, no duplicate allocator is created, and consumed UIDs and unexpired relay quarantine remain protected

### Requirement: A lane's runner reads committed lane profiles

Each lane MUST run its test runner under committed profiles: a shared payments profile holding the lane double's target, accounts, CA bundle path and buyer credentials, then a profile of the lane's own holding only what differs by lane, selected by the lane target's choice of profiles. The runner's environment MUST carry no payments setting or credential. The buyer's payments token MUST reach the buyer process under the variable the payments settings name, written by the harness from its resolved settings. Every value a lane profile restates from a fixture or identity file MUST be held to it by a test.

#### Scenario: A lane runs its payment scenario

- **WHEN** a lane target runs its markers against its stack
- **THEN** the runner loads the shared payments profile and the lane's own profile, and the payment scenario reaches the double with the configured CA and the buyer's token

#### Scenario: A run selects no lane profile

- **WHEN** the runner runs with no lane profile selected
- **THEN** it has no payments target, and the payment scenarios report their blocked prerequisite

#### Scenario: A restated value drifts from its fixture

- **WHEN** a lane profile states a token, account or key that differs from the fixture or identity file it restates
- **THEN** a repository test fails naming both

### Requirement: An external-topology scenario extends a locally verifiable scenario

An end-to-end scenario that makes a deal against services or hosts this repository does
not deploy — a hosted payments target, a real host — MUST extend a locally verifiable
scenario that runs against this repository's own stack. It MUST share that scenario's
stages wherever their bodies agree and add only the stages its external parts require.
It MAY take the complete scenario's form, running the shared stages to the scenario's
end, or the live verification form, which runs the shared stages only until the
external producer's output and compares that output with the locally verifiable
scenario's expectation ("A live verification scenario compares a producer's outputs
with a lane's expectations"). An external-topology scenario that makes no deal,
observing state that such deal scenarios left on the same stack, extends no scenario
and MUST name the scenarios whose state it reads. Setup or teardown that needs
knowledge this repository lacks, such as funding a payer account, MUST be left to the
deployment and MUST NOT be performed by the scenario.

#### Scenario: An external-topology scenario is added

- **WHEN** a scenario making a deal against a real host or a hosted payments target is
  added
- **THEN** a locally verifiable scenario running the same shared stages runs in a
  pipeline lane, and the external scenario adds only the stages its external parts need

#### Scenario: A live verification scenario stops at the producer's output

- **WHEN** an external-topology scenario takes the live verification form
- **THEN** it runs the shared stages until the producer's output, compares that output
  with the locally verifiable scenario's expectation, and runs none of the stages that
  scenario runs after it

#### Scenario: An external-topology follow-up makes no deal

- **WHEN** an external-topology scenario reads and changes only state the deal scenarios
  left on the same stack
- **THEN** it extends no locally verifiable scenario, and it names the scenarios it
  follows

#### Scenario: The deployment has not funded the payer

- **WHEN** an external-topology payment scenario runs and the payer cannot approve
- **THEN** the scenario fails or skips naming the payer, and performs no funding itself

### Requirement: Real-provisioning qualification scenarios make the owed observations

External-topology modules MUST make the runbook's observations 2, 4, 5 and 6 against a
configured real-provisioning target and payments target: observations 2, 4 and 5 by
extending the buyer purchase, and observation 6 as a follow-up that makes no deal, run
after them on the stack their purchases populated. Each MUST belong to no default lane,
MUST report a blocked skip without both targets, MUST skip a stage whose topology input is absent naming that input, and MUST
never wait out the wall clock for a state it can step to.

- Observation 2 MUST buy two CPU-only VMs, hold a heartbeat on the first guest across
  the second's create and teardown, end both leases through the watchdog's expiry path,
  and read the host's diagnostics before, during and after.
- Observations 4 and 5 MUST run the normal bare-metal cycle and then the successor and
  refusal cycle in one module, ending each lease by the buyer's teardown, and check no
  GPU.
- Observation 6 MUST reapply both hosts' canonical registrations and run a publication
  cycle, reading the consumed-UID history through the working-data operator route before
  and after.

A module whose stage fails after the buyer approved a payment MUST, in its cleanup, refund
that payment if it is not refunded, unless the module had begun ending the purchase
itself, and MUST end a delivered guest or host through its lease's own lifecycle; it MUST
report by negotiation and transaction any payment it cannot refund and any delivery it
cannot end. A purchase the module ended itself is left as it is.

#### Scenario: The first session survives the second guest

- **WHEN** the observation 2 module creates and then tears down the second guest
- **THEN** the first guest's heartbeat shows no gap over five seconds and both leases end
  through back-dating and stepped watchdog cycles

#### Scenario: A host service restarts during observation 2

- **WHEN** the host's diagnostics show the management unit's invocation changed, or
  libvirtd's restart count grew, between the reads
- **THEN** the observation 2 module fails naming the unit

#### Scenario: Grant admission is read from the plugin's log

- **WHEN** a relayed lease is delivered and the target names the relay's admission log
- **THEN** the module requires an `admit` line, verified, whose `jti` is the reservation,
  and whose remote port and `kid` are the remote port and grant key that the relay's
  leases read records for that same lease, not the relay's active key

#### Scenario: A topology input is absent

- **WHEN** the target names no management unit or no admission log
- **THEN** the stage that needs it skips naming the field, every other stage runs, and
  each observation that requires the skipped stage is recorded unproven naming the
  field, even when its other stages pass

#### Scenario: The refusal is observed

- **WHEN** the successor cycle's reclaim meets the planted foreign descendant
- **THEN** the reclaim job is queued for retry with its error recorded and a next retry
  time set, its log names the descendant, the lease stays `releasing`, and after
  fixture-only repair the same job completes

#### Scenario: Registration is reapplied

- **WHEN** the observation 6 module reapplies the canonical registrations and runs a
  publication cycle
- **THEN** existing listings are adopted with identities, states and pauses intact, no
  duplicate host, pool, resource, allocator or listing appears, unexpired relay
  quarantine is retained, and the consumed-UID history is unchanged
- **AND** the listing comparison preserves the entire existing history, including
  closed listings; adding, dropping, replacing, reopening or changing the pause of
  any historical listing fails the observation

#### Scenario: A qualification stage fails after the payment is approved

- **WHEN** a stage of a qualification module fails after the buyer approved a purchase's
  payment, before the module ended that purchase
- **THEN** the module's cleanup refunds the payment as the seller, retrying while its
  receipt may still verify, unless the module had begun ending the purchase, then ends
  any guest or host delivered for it through its lease's expiry or reclaim
- **AND** a refund that stays refused, or a delivery that cannot be read or ended, fails
  the cleanup naming the purchase's negotiation and transaction

#### Scenario: No target is configured

- **WHEN** the real-provisioning target or the payments target is absent
- **THEN** each qualification module reports a blocked skip and writes nothing to the
  stack

### Requirement: A real resource's listing offers every composed deal mechanism

On a real-provisioning target, the listing on the target's resource MUST offer a
settlement option for each deal mechanism the storefront composes and reports ready,
Alkahest and Arkhai payments, created or adopted through one shared helper; contact
exchange settles no deal and is stated on no compute listing. A module adopting the
listing MUST require it to offer that module's own mechanism and otherwise MUST fail
naming the listing and its options, changing nothing.

#### Scenario: An Alkahest module and a qualification module share a stack

- **WHEN** both run against one stack composing Alkahest and Arkhai payments, in either
  order
- **THEN** both adopt the same listing, and no second listing is created

#### Scenario: The listing lacks the module's mechanism

- **WHEN** a module finds the resource's listing offering no option of its mechanism
- **THEN** it fails naming the listing and its options before any deal

#### Scenario: Closed listing history accompanies an open target listing

- **WHEN** the target resource has closed historical listings and exactly one open
  listing of the required shape offering the module's mechanism
- **THEN** the module adopts that open listing, preserves the closed history, and
  creates or reopens no listing

#### Scenario: No unique open target listing exists

- **WHEN** the resource has only closed listings, multiple open listings, or a
  listing with an unknown status
- **THEN** the module refuses before any deal, naming the listings and changing
  none of them; closed history does not permit replacement creation

### Requirement: VM payment scenarios declare their configured delivery allowance

VM payment scenario listings and purchase option checks MUST use
`PAYMENTS.VM_DELIVERY_DEADLINE_SECONDS`, defaulting to 300 seconds. A named value
MUST be a positive integer or decimal integer string; malformed values MUST fail
before publication. The CLI wait MUST be at least that allowance. Configured
dispute coverage MUST cover it, with authority minimum coverage still validated
by the service. Accepted Agreement deadlines and late-delivery checks MUST remain
unchanged by the setting.

#### Scenario: A run declares a longer setup allowance

- **WHEN** the run names a delivery allowance and sufficient dispute coverage
- **THEN** publication states that allowance, the purchase requires it, and the CLI
  waits at least that long without changing an existing Agreement

#### Scenario: Delivery allowance is invalid or differs from an existing option

- **WHEN** the setting is malformed, nonpositive, or differs from the option
- **THEN** publication or the purchase's option check fails before payment

### Requirement: The real-provisioning target names diagnostics and admission inputs

Target version 2 MUST accept an optional `management_unit` on a VM host, a systemd
service unit name, and an optional `admission_log` on relay access, an absolute
harness-local path. An invalid unit name or a relative path MUST be refused naming the
field.

#### Scenario: A relative admission log path

- **WHEN** a relay access names `admission_log` as a relative path
- **THEN** the target is refused before any stage, naming the field

### Requirement: Pipeline scenarios advance only by their own steps

An end-to-end scenario in a compute pipeline lane — the VM or bare-metal lane, whose
modules hold their lane's timers — MUST prove a deterministic sequence of state changes,
never the passage of time. A transition a service's timer would make MUST be made
by the stage stepping that loop while it is held. A stage MUST wait only for an effect of
a request it made, bounded, and MUST NOT wait for a duration or a window to pass. Where a
service reads another's state live, the stage MUST read the effect once after its step
rather than poll for it.

#### Scenario: A buy reaches ready with convergence held

- **WHEN** a compute-lane scenario runs `market buy` while its lane's fulfillment
  convergence is held
- **THEN** the stage advances convergence once the buy's job is submitted, and the buy
  reaches `ready` with no convergence timer cycle

#### Scenario: A stage awaits a message its request sent

- **WHEN** a stage's request causes a service to send a message off the request path,
  such as an introduction's seller-side delivery
- **THEN** the stage waits for that message, bounded, and fails naming it if it does not
  arrive

#### Scenario: A behaviour depends on a window passing

- **WHEN** a behaviour is defined by a window or interval elapsing, such as the
  introduction retention sweep
- **THEN** no pipeline stage waits for it; a test at the level that can drive the clock
  proves it

### Requirement: Lanes run a mediation double that answers from programmed rules

Every lane MUST run a mediation double, recommended by the lane's registries with a rule system the double holds, that reproduces the dispute authority's API mechanics — authentication, idempotency, the filing's admission checks, its public description with its rule systems and their default, signed per-agreement records and cursors, the respondent listing, the closed-case refusal, extensions at the payments double, execution of a ruling's per-part `reverse`, `stop` and `penalty` effects and the record of its delivery end — and takes every ruling from a scenario-programmed rule or operator decision. A `stop` MUST be applied as one stop event from the double's own account through the part's `chosen` stop entry, carrying the partial-period treatment the ruling names; when its time has passed, payments stops the part now, and once the stop is accepted the double MUST reverse to the payer the earnings beyond what a stop at that time would have earned under that treatment, less what earlier reversals of the part returned, a penalty's excepted, as far as the part still holds them, attributed to the stop, as the dispute authority documents a stop effect and nets a revision against earlier rulings, and MUST send no such reversal when there is none. A `penalty` MUST be applied as reversals of earned amounts still held, across the transaction's parts in mandate order, up to the penalty and no further than what is held. A ruling whose basis is `adjudicator` MUST state the adjudicator's id and key, which the double records on the ruled entry; the double MUST refuse at install one that lacks them, or a ruling of another basis that states them. It MUST NOT compute a ruling, and with no matching rule it MUST rule nothing. It MUST refuse at install, and install nothing for, a rule or decision whose ruling carries an `award`, which the contract makes unexecutable on `arkhai.payments.v1`.

#### Scenario: A case is filed with no rule installed

- **WHEN** a party files a case and no rule matches it
- **THEN** the double accepts the filing, sends `extend` for each part to the payments double as the authority's own account, and reports each part `held` with its reference, or, when payments refuses it as nothing held, `not_held` with a reason classified from the part's signed amounts: `paid_out` when any money was released, otherwise `reversed` when any was reversed or refunded, otherwise `nothing_held`
- **AND** the case stays open and unruled, unless every part is `not_held`, when the contract's automatic dismissal closes it with nothing held

#### Scenario: A filing's Agreement is not the payment's

- **WHEN** a party files a case whose Agreement's JCS SHA-256 differs from the `deal` in the transaction's signed payment receipt
- **THEN** the double rejects the filing with `agreement_hash_mismatch`, reserves no case, and extends no part

#### Scenario: A claimed end is ahead of the double's time

- **WHEN** a party files a `delivery_end` whose `ended_at` the double's time has not reached
- **THEN** the double refuses it `400 invalid_request`, reserves no case, extends no part and keeps nothing under its key, and the identical filing under that key is accepted once its time reaches `ended_at`

#### Scenario: Protection cannot be established

- **WHEN** the payments double refuses an extend for any reason but nothing held, or cannot be reached
- **THEN** the filing is answered `error` with `protection_incomplete`, no part is reported `not_held`, and a retry under the same key completes the filing once payments answers

#### Scenario: A programmed ruling is applied

- **WHEN** a rule supplies a ruling's basis, delivery end and per-part effects for a matching case
- **THEN** the double records the ruling in the signed per-agreement record, applies each effect at the payments double with a stable effect key and the case reference, and then lifts only that case's extensions

#### Scenario: A programmed ruling stops a rate part

- **WHEN** a rule or operator decision rules `stop` with `returned` on a running rate part
- **THEN** the double sends one stop event as its own account through the part's `chosen` entry with `returned`, the payments double records the part stopped with cause `authority`, and a repeated application sends the same event

#### Scenario: A programmed stop's time has passed

- **WHEN** a rule or operator decision rules `stop` with `returned` at a time before the double's clock, on a rate part that has earned a period since that time
- **THEN** the double sends the stop event with no time, and once payments accepts it sends one `reverse` of the earnings beyond what a stop at that time would have earned, as far as the part holds them, carrying the stop's effect id under a key beneath the stop's
- **AND** a stop at a passed time with nothing earned since, or at a time not yet reached, is followed by no reversal

#### Scenario: A later case's stop on a part an earlier ruling stopped

- **WHEN** a ruling's `stop`, at a time before the part's stop, applies to a rate part an earlier case's ruling stopped, that ruling having reversed earnings past its own stop's time and taken a penalty
- **THEN** payments answers the stop with the stop the part holds, and the double reverses what that stop settled beyond what a stop at the later ruling's time would have earned, less the earlier stop's reversal and not the penalty's, as far as the part holds it

#### Scenario: A programmed penalty exceeds what is held

- **WHEN** a ruling's `penalty` exceeds the earned amounts still held across the transaction's parts
- **THEN** the double reverses what is held, part by part in mandate order, and nothing beyond it

#### Scenario: A rule programs an award

- **WHEN** a scenario installs a rule or decision whose ruling carries an `award`
- **THEN** the double refuses it with a typed code and installs nothing

#### Scenario: A ruling waits at its gate

- **WHEN** a rule's ruling with a delivery end and a reverse is held at its gate
- **THEN** the double records the ruled entry with the delivery end and the reverse `prepared`, sends nothing to payments, and applies both, lifts the case's extensions and closes the case only once the rule is resumed

#### Scenario: Payments fails between two effects

- **WHEN** the payments double refuses or drops a ruling's second effect after the first committed
- **THEN** the ruling is recorded as incompletely applied, and resuming applies the remaining effect without applying the first twice

#### Scenario: Closing a case still applying its ruling is refused

- **WHEN** a scenario closes a case whose ruling has an effect payments has not applied
- **THEN** the double refuses the close, lifts nothing, and the case stays applying with its effect prepared

#### Scenario: Appends follow the contract

- **WHEN** either party appends evidence to an open case, or the payer appends concurrence, or anyone appends to a closed case
- **THEN** the evidence is recorded under its actor and idempotency key, the payer's concurrence is refused because only `mandate.to` may concur, and the closed case refuses the append

#### Scenario: A party reads after an absence

- **WHEN** a party reads an agreement's record from its retained cursor
- **THEN** it receives the signed entries after that cursor in sequence, an authorized party reading an agreement with no cases receives an empty signed page, and an unknown agreement or unauthorized reader receives the contract's refusal

#### Scenario: The double's deviation is stated

- **WHEN** a payee files, or concurs in, a `delivery_end` claim that the dispute authority would rule mechanically
- **THEN** the double rules it only when a rule says so, and its README and this specification state that deviation from its producer

#### Scenario: A programmed ruling is an adjudicator's

- **WHEN** a rule supplies a ruling with basis `adjudicator` and the adjudicator's id and key
- **THEN** the signed ruled entry carries that basis, id and key, and its effects are applied as any ruling's

#### Scenario: A lane's deal names a rule system

- **WHEN** a lane's buyer takes a hosted option from a storefront relying on its registry's recommendation
- **THEN** the listing's option and the Agreement name the rule system the lane's registries recommend

### Requirement: Lane double controls are typed deterministic steps

Every lane double — the payments, mediation and account doubles — MUST offer controls through one typed contract and client, shared with the end-to-end harness: when→then rules with refusals and transport faults, the mediation double's filing overrides, rulings, effects gate, operator decisions, closes and case listing, the payments double's funding, receipt-signer rotation and rate-part reservation, the account double's account programming, device-code approval and refresh-token expiry and revocation, and rule listings. Controls MUST be lane-private, authenticated by a fixture token, and each MUST act only when the scenario advances it. The payments double MUST reserve a started rate part's further periods only when its reservation control is called, never on its own: the control reserves each of the transaction's running rate parts — started and not stopped — through the instant the scenario names, as far as the part's end and the payer's balance allow, and answers, for each such part, the instant it is then reserved through. The control MUST refuse a transaction with no running rate part with a typed code and change nothing. Transport faults MUST apply only to the contract's API routes, never to the control routes. Every rule MUST state its `match`, and an unavailable rule MUST state `match: {}` and covers every contract API route. A control MUST refuse an unknown or malformed target with a typed code and install nothing. Each control the VM controls scenarios do not exercise — funding, signer rotation, refusal with a published code, the filing-answer override, close without ruling and the rule listing — MUST be proven by its double's suite through the typed client over HTTP, and so MUST the reservation control.

#### Scenario: A response is lost after commit

- **WHEN** a drop-after-commit rule matches a request
- **THEN** the double commits the request and abandons its response, the caller sees a transport error, and a retry under the same key returns the original result without a second effect

#### Scenario: A double is unavailable

- **WHEN** an unavailable rule with `match: {}` is installed on a double
- **THEN** every API request's response is abandoned and its callers see a transport error, never an HTTP error status
- **AND** the control routes still answer, and removing the rule restores the API

#### Scenario: An unavailable rule is scoped

- **WHEN** a scenario installs an unavailable rule whose `match` is not empty
- **THEN** the double refuses it as an invalid request and installs nothing

#### Scenario: A rule states no scope

- **WHEN** a scenario installs a rule without `match`
- **THEN** the double refuses it as an invalid request and installs nothing

#### Scenario: A finaliser removes rules

- **WHEN** a scenario deletes a rule that has matched or completed, and then deletes a rule that does not exist
- **THEN** the first is removed from the listing, and the second is reported not found

#### Scenario: A call is refused with a published code

- **WHEN** the payments double's suite installs a refusal rule and calls the matching route through the payments kit's client
- **THEN** the client receives the rule's published status and code, and the rule listing counts the match

#### Scenario: An account is funded

- **WHEN** the payments double's suite funds an account through the typed client
- **THEN** the account's balance read through the payments kit's client shows the funding

#### Scenario: A rate part's further periods are reserved

- **GIVEN** a started rate part whose payer's balance funds one period beyond its first reservation
- **WHEN** the payments double's suite calls the reservation control through the typed client, naming the Agreement's end
- **THEN** the control answers the part reserved through one period past its first reservation, and the transaction's signed snapshot through the payments kit's client shows that instant as its funded boundary
- **AND** with injected time set to that boundary, the next read shows the part's `terms` stop there

#### Scenario: A reservation is refused when no rate part runs

- **WHEN** the payments double's suite calls the reservation control through the typed client for a transaction whose rate part has not started, then for one whose only part is once-only, then for one whose rate part has stopped
- **THEN** each call is refused with the code `no_running_rate_part`, and the transaction's signed snapshot through the payments kit's client is unchanged

#### Scenario: A rate part is not reserved unasked

- **WHEN** the payments double's injected time is set past a started rate part's first reservation and no reservation control was called
- **THEN** the next read shows the part's `terms` stop at its first reservation's end, whatever the payer's balance

#### Scenario: A scenario leaves a rule behind

- **WHEN** a module ends with a rule still installed
- **THEN** the rule listing shows it with its matched and waiting counts

### Requirement: A lane-owned mediation target fails rather than skips

Each lane's runner MUST read its mediation target, CA bundle path, the buyer's mediation token and the control token from its committed lane profile, and the buyer MUST receive its token under the variable its dispute credential names. An unready lane-owned mediation target MUST fail setup by name; an unready external one MUST report a blocked skip.

#### Scenario: The lane's mediation double is not ready

- **WHEN** a lane's mediation target is marked its own and does not report itself ready
- **THEN** setup fails naming it, before any scenario stage

### Requirement: Controls scenarios prove the lane's dispute wiring in the VM lane

The VM lane MUST run exactly six controls scenarios, each a module of its own on its own once-only deal, that prove, end to end through the storefront's dispute servicing: a programmed ruling with a delivery end, an operator decision without one, a lost filing response, an unavailable mediation double, payments losing an effect's answer and then unavailable while a ruling is applied, and lane time set past a hold. Each stage MUST advance one side effect through the services' typed clients, the doubles' control client, or the mediation kit's dispute adapter, never a raw HTTP call; where a scenario needs a case on a delivering deal, the harness MUST file it as the buyer through that adapter. A stage MUST NOT step the storefront's servicing while a ruling waits at its gate.

#### Scenario: A programmed ruling ends delivery

- **WHEN** the buyer files on a delivering deal, a gated rule's ruling with a delivery end and a reverse is resumed, and the storefront then steps its servicing
- **THEN** the payments double shows the reverse, and the storefront records the end with cause `ruling` and begins teardown

#### Scenario: An operator discount leaves the deal running

- **WHEN** the buyer files on a delivering deal, the storefront answers the case, and an operator decision reverses part of the held money with no delivery end
- **THEN** the reverse lands, the case's extensions are lifted, and delivery stays active

#### Scenario: A filing response is lost

- **WHEN** the response to the storefront's filing is dropped after commit and the storefront files again
- **THEN** the dispute adapter adopts the one filed case and no second case exists

#### Scenario: Mediation is unavailable while a deal runs

- **WHEN** mediation is unavailable while the storefront steps the servicing of a delivering deal with a case on record
- **THEN** it reports the authority unreachable and delivery stays active, and once the outage is removed its next step reads the authority again

#### Scenario: Payments holds a ruling before it completes

- **WHEN** payments loses its answer to the first of two reverses an operator decision rules, and is then unavailable while the decision is repeated
- **THEN** the storefront shows the ruling unapplied and the case not closed, and once payments answers, repeating the decision completes the ruling with exactly one reverse per effect

### Requirement: The in-lane payments double mirrors the service and proves its engine's surface

The VM, bare-metal and API-credit lanes MUST each run a payments double that wraps the payments kit's `PaymentsAuthority` engine and mirrors the payments service's HTTP API: its routes, bearer authentication, approval admission, read authorization, idempotency and error codes. The double MUST always sign `livemode: false`, MUST be reached over HTTPS under a lane CA the lane's callers trust through their configured CA bundle paths, and MUST hold only labelled public development fixtures. Its suite MUST prove the rate and hold surface its engine serves through the kit's real client. A lane result MUST be labelled lane-double evidence, never hosted-ledger, funding or live evidence.

#### Scenario: A lane's once-only payment scenario runs

- **WHEN** the bare-metal or API-credit lane runs its payment scenario
- **THEN** the scenario approves, receives a verified receipt and is refunded through the double, and does not skip

#### Scenario: The VM payment scenario runs

- **WHEN** the VM lane runs its payment scenario
- **THEN** it approves, receives a verified receipt, delivers, replays the commit and reaches servicing through the double, and its operator-end case and refund stages run against the lane's mediation double, without skipping

#### Scenario: An approval is retried after its mandate expires

- **WHEN** a payer repeats an approval the double has already made, after the mandate's expiry
- **THEN** the double returns the original receipt rather than refusing the mandate as expired

#### Scenario: The double mirrors a refusal

- **WHEN** a caller approves a mandate it is not the payer of, or reads a transaction or balance it may not read
- **THEN** the double refuses it with the payments service's status and error code

#### Scenario: The rate and hold surface is proven

- **WHEN** the double's suite drives rate parts, stops with notice, per-part ends, exhaustion, `afterStop` holds, partial reverses and `extend` and `lift` through the payments kit's client over HTTP
- **THEN** each answer and refusal is the engine's, and the earliest pending stop takes effect when the double's injected time reaches it

#### Scenario: A result against the double is reported

- **WHEN** a lane's payment scenario passes against the doubles
- **THEN** it is labelled lane-double evidence with each double's installed contract hashes, and establishes SCM's use of the boundaries, not either service's ledger, funding, adjudication or availability

### Requirement: A compute buyer purchase settled through Arkhai payments runs in each compute lane against the lane doubles

The VM and bare-metal lanes MUST each run a buyer purchase that discovers, negotiates and
pays through the shipped buyer CLI (`market buy`, `market bare-metal buy`) in
`arkhai.payments.v1` against the lane's payments double, delivers through mock
provisioning, and ends: the VM lease through back-dating and a stepped lease-watchdog
cycle, the bare-metal lease through the buyer's `market bare-metal end`. The
purchase stages MUST be defined once and shared by every scenario that buys this way,
and each stage MUST log the identifiers it reads. The bare-metal lane's purchase is its
qualified payment purchase, which runs the shared stages and inserts its own; the VM
lane's purchase lists a resource of its own on a registered host, since a listing's
binding to its resource outlives the listing.

#### Scenario: A VM lane purchase completes

- **WHEN** the VM lane runs its buyer purchase
- **THEN** `market buy` approves the payment, the seller delivers after a verified
  receipt, and back-dating the lease and stepping one watchdog cycle tears the guest down
  and releases its capacity

#### Scenario: A bare-metal lane purchase ends by the buyer

- **WHEN** the bare-metal lane runs its buyer purchase and the buyer runs
  `market bare-metal end`
- **THEN** the reclaim runs and the whole host's capacity is restored

#### Scenario: The bare-metal purchase's steps change

- **WHEN** a discovery, purchase, correlation, delivery or buyer-teardown step of the
  bare-metal lane's purchase changes
- **THEN** it changes in the shared stage, and the observation 4 and 5 module runs the
  changed stage without an edit of its own

#### Scenario: A purchase is checked against its payment records

- **WHEN** a buyer purchase completes
- **THEN** each transaction is bound to its Agreement, its receipt covers that mandate,
  its snapshot names the configured payer and payee with gross equal to the Agreement's
  price, and the payer's available balance fell by exactly the scenario's own debits

#### Scenario: The buyer's delivery-end filing reaches the mediation double

- **WHEN** the bare-metal buyer's end files a delivery-end case with the lane's
  mediation double and no rule matches it
- **THEN** the case is filed and each part reported held or not held, nothing is ruled,
  and the scenario does not read the filing as a ruling or refund

### Requirement: Rate mechanics qualification consumes the shared lane contract
Rate mechanics qualification MUST follow "External payment qualification names its target" and label each result lane-double evidence or live evidence, as "The in-lane payments double mirrors the service and proves its engine's surface" does. It MUST retain kit and vector evidence production, while the rate lane rows consume the lane's shared lane time. It MUST NOT add an evidence label or claim live behavior from a double.

#### Scenario: Mechanics run against the lane double
- **WHEN** rate adapter mechanics pass against contract fakes or the lane double
- **THEN** evidence is labelled lane-double evidence with the installed contract hashes and makes no hosted-readiness or live-authority claim

#### Scenario: Required authority vectors are absent
- **WHEN** producer-published signed pre-start/post-start snapshot, start or partial reversal vectors are unavailable
- **THEN** the corresponding authority-conformance claim remains unproven
- **AND** double-generated traces do not replace producer evidence

#### Scenario: The adapter is tested without lane services
- **WHEN** kit rate integration tests run
- **THEN** they exercise the shared clock-injected payments authority engine and verified vector fixtures without starting lane HTTP tooling

#### Scenario: Fixtures use the shipped presets with default buyers
- **WHEN** a spot or on-demand command fixture is prepared
- **THEN** it uses the shipped presets under a lane declaration listing returned, with a default buyer
- **AND** a charged variant is a separate observation whose buyer waives each charged term through its per-term waiver

### Requirement: Every party in a lane shares one lane time the scenario sets

Each Compose lane MUST run every party on injected time: every storefront, provisioning service, registry, the API-credits service, the sample app and each lane double where the lane runs them, and the buyer, with the harness's own signing clients reading its process source. One harness fixture MUST set every party at the session's start to the wall instant at that moment, or to the latest instant a party already holds when that is later, so the start never sets a party back — a party whose instant the start cannot read holds none, and one that then refuses the instant set fails the setup naming it — and its set MUST move, in order, the harness's own source, each service, the lane doubles and the sample app, the chain and the buyer's lane-time file to one instant, then read every party's status and fail naming any that does not report it, a party whose status has no time section among them. Lane time MUST only move forward and MUST never be reset; a stage MAY set any forward instant, and a backward set MUST fail naming the party and both instants. A party the run's profile names but cannot reach MUST fail the setup rather than skip.

#### Scenario: Funds run out without waiting

- **WHEN** a rate deal's funding reaches its boundary at 1794823200 and a stage sets lane time to 1794823200, then steps the storefront's servicing and the lease watchdog
- **THEN** the storefront records the exhaustion stop, the site ends the lease at 1794823200, and teardown follows, with no wait on wall time

#### Scenario: A party misses a set

- **WHEN** a lane-time set leaves one registry at its previous instant
- **THEN** the fixture fails naming that registry and the instant it reports

#### Scenario: An older image ignores the setting

- **WHEN** a lane configures injected time for a service image that predates the setting, which boots on wall time
- **THEN** the session fixture fails naming that service, since its status has no time section

#### Scenario: A module follows an advanced one

- **WHEN** a module ends with lane time at 1794830000
- **THEN** the next module starts at 1794830000 or later, with every party reporting the same instant

### Requirement: The chain follows lane time

At the session's start and at every lane-time set, the fixture MUST set the lane chain's next block timestamp to the lane instant and mine a block, and MUST freeze the chain's block time between sets where the chain supports it.

#### Scenario: An escrow created after an advance

- **WHEN** lane time is set 3600 s forward and a buyer creates an escrow expiring one hour after the lane instant
- **THEN** the chain accepts it as unexpired

### Requirement: A run uses one time source throughout

A run MUST be injected or wall time throughout, and the session fixture MUST read the status of every party the run's profile names and fail naming a mix. Each Compose lane's profile MUST name every party the lane runs; the local Helm release's MUST name its storefront, provisioning service and registry, each credential named by the setting of the run's secrets profile that holds it. External-topology runs and runs against the local Helm release MUST run on wall time. There the lane-time helper MUST reach an instant only by waiting within a bound, and only when the Agreement fixes the instant or the scenario derives it from an authority's signed record of the effect of the scenario's own request. A stage needing any other instant MUST be a blocked skip naming the wall-time target, or naming that the run has no lane time where its profile names none. Shared stages MUST reach instants only through that helper.

#### Scenario: A time-driven module against a hosted target

- **WHEN** a module that sets lane time to a funding boundary neither fixed by the Agreement nor derived from the authority's signed answer to its own request runs against hosted authorities
- **THEN** its stage is a blocked skip naming the wall-time target, never a wait

#### Scenario: The issuer records the instant from which the reuse grace runs

- **WHEN** a hosted account service rotates a session's refresh token with a signed certificate and the scenario verifies its issue instant against the pinned issuer
- **THEN** the wall-time helper can wait within a bound until the instant derived from that issue instant, the configured reuse grace, and the configured bound by which the issuer's clock may trail the runner's

#### Scenario: A service in the local Helm release runs injected time

- **WHEN** the local Helm release's validation runs its scenarios and its storefront, provisioning service or registry reports injected time
- **THEN** the session fixture fails naming that service, before any scenario runs

### Requirement: Each lane double reads injected time the scenario sets

Each double MUST read time from the shared time component's injected source, set through `POST /test/time` with `{"now": <Unix seconds>}` behind its control bearer token, answering `{"source": "injected", "now": …}` and refusing an earlier instant with `time_moves_forward`; each double's status MUST report its source and now. Due authority state MUST become visible at the next read, with no background work. A lane's time MUST live only in that lane's parties.

#### Scenario: A once part's hold is passed

- **WHEN** a scenario sets lane time past a once part's release instant
- **THEN** the next read shows the part paid out, and a case the buyer files afterwards reports that part `not_held` with `paid_out` and is dismissed with nothing held

#### Scenario: Lanes run side by side

- **WHEN** two lanes run at once, in separate Compose projects or separate Helm validation namespaces, and one sets its lane time
- **THEN** the other lane's parties still report their own instant

### Requirement: The sample app follows lane time through a test control

The API-credits sample app MUST install its process time source from `APICREDITS_SAMPLE_APP_TIME_SOURCE`, `"wall"` by default or `"injected"`, and its metering middleware MUST read that source for every timestamp it signs and every response it verifies. Under injected time the app MUST serve `POST /test/time` with `{"now": <Unix seconds>}` and a status reporting its source and now, behind a control bearer token from its environment, with the doubles' answers and refusals, through `lane-double-controls`' models and client; the metering gate MUST exclude those routes. The metering middleware MUST offer no time control of its own.

#### Scenario: Metered calls continue after an advance

- **WHEN** lane time is set 3600 s forward in the API-credits lane and the buyer calls `/api/forecast` with a funded key
- **THEN** the middleware's signed consume request is accepted by the credits service and the call is charged one credit

#### Scenario: The control is not metered

- **WHEN** the harness sets the sample app's time with its control token
- **THEN** the gate does not charge or refuse the request

### Requirement: A recurring purchase is delivered end to end in each compute lane
Each compute lane MUST run one recurring-purchase scenario from a lane-only servicing declaration listing charged and returned, through the shipped buyer's approval and commit against the payments double, to a delivered deal the buyer ends by its own stop, labelled lane-double evidence. It MUST reach each instant by setting lane time and MUST leave no payment hold, mock rule or held loop behind.

#### Scenario: A buyer approves a recurring option
- **WHEN** a buyer selects a seller's recurring option in a compute lane and approves its mandate
- **THEN** the scenario asserts the published per-period price, the accepted Agreement's per-period charge, setup, initial reserve and maximum term as the buyer displays them, and the approved mandate's single rate part charging one period's price
- **AND** that the buyer displays them before its settlement stage approves is proved by each buyer's own application tests, not by the lane scenario

#### Scenario: The deal is delivered and billing starts
- **WHEN** the scenario sets lane time to the Agreement's start and steps delivery recovery
- **THEN** the site activates the lease, the payments double records the rate part's start after that activation, and the deal becomes available to the buyer

#### Scenario: The buyer's stop ends the delivered deal
- **WHEN** the scenario's buyer ends the delivered deal through its canonical `end` and the scenario steps `deal-servicing`
- **THEN** the payer's stop is accepted at the payments double, the started period is charged, the storefront records the buyer's entitled stop and tears the deal down, and the seller's list shows the deal `ended` once the release is proven

### Requirement: Rate deals are qualified in both compute lanes on lane time
Each compute lane MUST run, each on its own deal, under the shipped presets with a default buyer and a lane declaration listing charged and returned: funds running out, where the rate part's `terms` stop ends delivery at its effective time and is classified exhaustion; a spot seller's preemption, where the payments double holds the pending stop and the deal ends when it takes effect with the unstarted period returned; and the maximum term, where the rate part ends at the Agreement's end with `returned` and is classified the term end. Each row MUST reach its instants by setting lane time, never by waiting, and MUST be labelled lane-double evidence. A row that sets lane time past its deal's first reservation MUST first program the payments double's further reservation through its control, as the payments service's own scheduler would have reserved, in a stage of its own declared only where the double runs.

#### Scenario: Funds run out
- **GIVEN** a delivered on-demand deal whose payer balance funds one period beyond the part's first reservation
- **WHEN** the scenario reserves the part through the Agreement's end, sets lane time to the funded boundary the payments double then reports, and steps `deal-servicing`
- **THEN** the payments double records a `terms` stop at that boundary, after the first reservation's end and before the Agreement's end, the storefront classifies it exhaustion and tears the deal down at that instant, and the buyer's read says a top-up cannot revive it

#### Scenario: A spot seller preempts with notice
- **GIVEN** a delivered spot deal
- **WHEN** the seller runs `deals preempt`, the scenario sets lane time to the request's time plus the Agreement's seller notice and steps `deal-servicing`
- **THEN** the payments double held the pending stop until then, the storefront records the seller's entitled stop at its effective time and tears the deal down, and the unstarted period is returned

#### Scenario: The maximum term ends
- **GIVEN** a delivered on-demand deal whose payer balance funds the whole term
- **WHEN** the scenario reserves the part through the Agreement's end, sets lane time to the Agreement's end and steps `deal-servicing`
- **THEN** the rate part ends with `returned`, the storefront classifies the end as the term end, not exhaustion, and tears the deal down

### Requirement: The buyer's watchdog is qualified against a delivered deal
Each compute lane MUST run the buyer's watchdog against a delivered rate deal: the shipped `buy` with the opt-in monitoring from `available`; a killed command whose read shows `unmonitored` once lane time passes its last probe's staleness bound; the resumed run whose read shows `monitored`; and the disclosed endpoint ceasing to accept connections while the storefront's loops are paused, which yields one buyer stop. The shipped `buy`, its resume and the buyer's read MUST run in the harness's process, the deal's probe answering and every wait `buy` makes — its commit, its wait for the deal to become available and the watchdog's — stepped as the harness programs them through each buyer CLI's own probe and wait-clock factories, so that no probe leaves the harness, no case waits on real time, and nothing test-only ships with the CLI. Staleness MUST be reached by setting lane time. Each case MUST be labelled lane-double evidence.

#### Scenario: A watched purchase is monitored, goes stale when killed, and resumes
- **GIVEN** a rate deal whose `buy` runs in the harness's process with the watchdog opted in, waiting at the harness's gate for the deal to become available, its probe programmed to answer reachable
- **WHEN** the scenario sets lane time to the Agreement's start and steps delivery recovery, and the harness releases `buy`'s wait and steps one probe interval
- **THEN** the same command enters its watchdog, the buyer's read shows `monitored`, and the probe was built for the endpoint the deal disclosed
- **AND** after the harness interrupts the command and sets lane time past one interval, the probe timeout and the grace after its last probe, the read shows `unmonitored`
- **AND** after the buyer resumes the run and the harness steps one probe interval, the read shows `monitored`

#### Scenario: Access is lost while the storefront is paused
- **GIVEN** the resumed run of a delivered rate deal, and the storefront's loops paused
- **WHEN** the probe answers unreachable for the threshold of stepped intervals
- **THEN** the watchdog sends one payer stop and hint, which the payments double accepts, and the command exits with the outcome `stopped`
- **AND** the payments double's events for the transaction are the storefront's `start` and then the payer's stop, with nothing from the storefront between
- **AND** the storefront records the buyer's stop with no filing, and once the scenario steps `deal-servicing` the deal's teardown has begun

### Requirement: A live verification scenario compares a producer's outputs with a lane's expectations

The minimum expectation for a live verification scenario is that it verifies the
interactions between this repository's services and external systems that the locally
verifiable scenarios could not exercise. A live verification scenario MUST give the
live producer the inputs its locally verifiable scenario gave the producer's double,
produced by this repository's own client code, and MUST check that the producer emits
the outputs that scenario expected. It need test nothing else. The comparison MUST be
one assertion shared by both scenarios, stating which output fields it compares exactly,
which by relation, and which it ignores. The scenario MUST run on wall time, reach an
instant only where its own data fixes it or an authority recorded it as an effect of the
scenario's own request, and read an asynchronous output by polling the producer, bounded.
A producer output that differs from the expectation MUST fail the observation, never
skip it. A decision a person makes reaches the scenario only through a policy the
topology applies or through the scenario itself.

#### Scenario: The producer emits what the double emitted

- **WHEN** a live verification scenario sends the live producer the input its lane twin
  sent the double, and the producer's output agrees with the shared assertion
- **THEN** the observation is made, and no stage after the producer's output runs

#### Scenario: The producer emits something else

- **WHEN** the live producer's output differs from the shared assertion's expectation
- **THEN** the observation fails naming the field and both values

#### Scenario: The producer acts asynchronously

- **WHEN** the producer's output follows the scenario's request on the producer's own
  schedule
- **THEN** the scenario polls the producer's public read until the output appears or its
  bound passes, failing at the bound

### Requirement: Each live verification scenario states its topology requirements

Each live verification scenario MUST state, in prose beside its description in
`e2e-tests/README.md`, what a topology must provide for it, without naming any
infrastructure: what the scenario proves, its provisioning mode, the authorities it needs
and in which mode, its accounts and their starting balances, the rule system and any
adjudicator the ruling it reads needs, the run settings it reads, and the cleanup and
balance reset its caller owes between runs. A requirement the topology does not meet MUST leave the observations
needing it unproven, naming the requirement.

#### Scenario: A topology lacks the rule system a scenario needs

- **WHEN** a scenario needing an adjudicator runs against a topology whose dispute
  authority holds no rule system with it
- **THEN** its observations are unproven, naming that requirement, and are not reported
  failed

### Requirement: Rate deals and dispute filings are verified live against a prepared topology

The live verification scenarios MUST each extend their lane twin in the live
verification form, on a deal of their own, with mock provisioning, against Arkhai
payments in test mode and, where they file, a hosted mediation authority. They MUST
share their stages across the compute domains, each domain's module declaring the shared
live stages beside its own listing and purchase stages, and their topology requirements
MUST be stated per compute domain, never per storefront program. The VM scenarios:

- the buyer's stop: a payer stop is recorded with cause `payer` and `charged`, and the
  started period is charged;
- funds running out: with the balance the topology funds for N periods, a `terms` stop
  falls at the funded boundary with N periods settled;
- a spot preemption: a payee stop with notice is pending, then final at the authority's
  receipt plus the notice, with `returned` and the unstarted remainder refunded;
- the term end: the part ends at the Agreement's end with `returned`;
- the buyer's stop during a spot notice: the seller's notice is held pending, the
  buyer's own stop before it is due is recorded with cause `payer` and `charged`, and
  once the notice's instant passes the payer's stop stands with no payee stop;
- the term end after a late start: the site activates past the Agreement's start, and
  the part ends at the Agreement's end, inside a period, with `returned`;
- a seller's filing: the storefront's own `delivery_end` filing as the payee is accepted
  with each part protected, and the authority's ruling is read — an authority stop with
  `returned` and its reversal of any earnings since the end, the capped penalty, each
  reversal attributed to its effect by the id its payload names, its extensions lifted
  and the case closed;
- a deal never delivered: on an option pricing a setup charge, the delivery deadline
  passes with the deal undelivered, the storefront files `delivery_end` as the payee with
  `delivered: false` for the Agreement's start, and the authority's ruling is read — the
  setup charge returned whole, and the payer returned everything it paid;
- the setup charge alone held: on an option pricing a setup charge, the storefront's
  filing as the payee before the rate part has earned a period is ruled, and the
  Agreement's premature-stop penalty, capped at what the parts hold, is read as the
  authority takes it from the setup charge;
- the site's end before the buyer's case: with the site's end unheard, the buyer's own
  end stops the part and surrenders with the storefront's concurrence, the buyer's
  `delivery_end` is ruled as a payee-signed claim, and the payee's revision for the
  site's earlier end is then ruled — its stop answered with the payer's, the period the
  payer's stop charged beyond the site's end reversed, and the Agreement's first penalty
  taking what the part still holds;
- a buyer's contested case: the buyer's filing is contested by the storefront, and the
  ruling the rule system's adjudicator makes — an authority stop with `returned`, with
  its reversal of any earnings since the ruled end, and a reversal — is read;
- a contested case carrying both parties' evidence: after the buyer's watchdog stops the
  part, the buyer's filing carries the watchdog's observation and the stop's
  payments-signed snapshot, the storefront contests with its availability record, the
  case's record is read holding each item as filed and appended, and the ruling the rule
  system's adjudicator makes — a delivery end and a reversal, with no stop of the part
  its payer stopped — is read;
- a case over a paid-out part: after the buyer's stop the part pays out at its release
  instant, the buyer's filing is accepted with the part not held for `paid_out`, and the
  case is dismissed with nothing held and no money moved;
- a revision: after the seller's filing is ruled and closed, the storefront records an
  earlier seller failure and files the payee's revision, and the authority's ruling is
  read — basis `payee_filed`, a delivery end at the earlier instant, a stop whose
  reversal covers only the earnings between the two ends, no penalty under an option
  stating none, its extensions lifted and the case closed — compared with its lane
  twin's through one shared assertion. That a premature-stop penalty is taken at most
  once across two payee rulings is not observed live: it rests on the dispute
  authority's `payee-revision-after-payee-ruling` trace and on the shared assertion's
  unit cases with a penalty.

The bare-metal scenarios, each bought by a default buyer under the shipped presets
through the bare-metal buyer's own purchase command:

- the buyer's stop: on an option pricing a setup charge, the buyer's own bare-metal end
  records a payer stop with cause `payer` and `charged` on the rate part, the started
  period is charged, and the setup charge is kept by the seller;
- a spot preemption: the bare-metal storefront's notice is pending, then final at the
  authority's receipt plus the notice, with `returned` and the unstarted remainder
  refunded.

The topology's dispute authority MUST hold the rule system the buyer's registry
recommends for it, and every deal of a scenario that files MUST name that rule system in
its Agreement. Each such scenario MUST read the authority's description through the
mediation client before it buys anything, and where the authority does not hold that rule
system with what the scenario needs, the observations that need it are unproven, naming
the requirement: the mechanical rules for the seller's filing, the never-delivered deal
and the setup charge alone held; the mechanical rules with a payee's revisions for the
revision and the site's end before the buyer's case; and the adjudicator
`contested-payer-end` for the two contested cases. The case over a paid-out part needs
nothing of its chain. That adjudicator, once the payee has answered, rules with basis
`adjudicator`: on a part still running, a delivery end, a `stop`
returning its period and a `reverse`, in that order; on a part its payer has already
stopped, a delivery end and a `reverse`, in that order, with no `stop`. A contested case
ruled with another basis, or by another adjudicator, MUST NOT count as made. The case over a
paid-out part MUST require a dispute authority advertising a minimum filing window short
enough for the part to pay out within the run; without it that observation is unproven,
naming the requirement.

Each MUST be labelled live evidence with public-safe provenance. Evidence a scenario
needs a live deployment for MUST be supplied by a coordinator that deploys the topology
and runs the scenario, as a sanitized summary naming no host, project or path, each
observation made, failed or unproven; a change MUST declare the scenarios whose evidence
it gates on and, for each, the minimum commit holding the scenario in the form it needs.

#### Scenario: Funds run out on a live target

- **WHEN** the funds-exhausted scenario runs against a topology that funded its payer for
  N periods
- **THEN** it reads the funded boundary from the signed snapshot, polls until the part's
  stop, and compares the stop's cause, instant and settled amount with its lane twin's
  assertion

#### Scenario: The seller's filing is ruled live

- **WHEN** the seller-filing scenario's storefront files as the payee on a running rate deal
- **THEN** it reads the authority's ruled entry and the payment snapshot through the public
  clients and compares the stop and its reversal, the penalty and the closed case with
  its lane twin's assertion

#### Scenario: A revision is ruled live

- **WHEN** the revision scenario's storefront files the payee's revision on a deal naming a
  rule system whose mechanical rules rule revisions
- **THEN** it reads the authority's ruled entry and the payment snapshot through the
  public clients and compares the basis, the delivery end, the stop's reversal, the
  absence of a penalty under an option stating none and the closed case with its
  lane twin's assertion

#### Scenario: The authority does not rule revisions

- **WHEN** the revision scenario runs against a dispute authority whose description gives
  the named rule system no mechanical rules, or mechanical rules without revisions
- **THEN** the revision observation is unproven, naming the requirement, and is never
  reported made

#### Scenario: A never-delivered deal's setup charge is returned live

- **WHEN** the never-delivered scenario's deal on a setup-priced option passes its
  delivery deadline undelivered and the storefront files `delivery_end` with
  `delivered: false`
- **THEN** it reads the authority's ruling and the payment snapshot and compares the
  setup charge's return and the payer's refund with its lane twin's assertion

#### Scenario: A contested case carries both parties' evidence live

- **WHEN** the buyer files carrying its watchdog's observation and its stop's
  payments-signed snapshot on a part its payer stopped, and the storefront contests
- **THEN** the scenario reads the case's record holding the buyer's two items and the
  storefront's contest as their evidence classes, and the adjudicator's ruling of a delivery
  end and a reversal with no stop, compared with its lane twin's assertions

#### Scenario: A contested case is not ruled by the adjudicator

- **WHEN** a live contested case's rule system holds the adjudicator and the case is ruled
  with basis `operator`
- **THEN** the ruling's observation fails, and is never reported made

#### Scenario: The Agreement names another rule system

- **WHEN** a scenario that files has bought its deal and the Agreement names no rule system,
  or not the one the buyer's registry recommends
- **THEN** the scenario fails before it files, rather than passing on the authority's default

#### Scenario: A paid-out case is unproven on a production-shaped window

- **WHEN** the paid-out scenario runs against an authority whose advertised minimum
  filing window does not let the part pay out within the run
- **THEN** it is a blocked skip naming the short-filing-window requirement, and the
  observation is unproven, not failed

#### Scenario: A bare-metal deal is bought and stopped live

- **WHEN** a default buyer buys the bare-metal storefront's setup-priced on-demand option
  through the bare-metal purchase command and ends it by its own stop
- **THEN** the scenario reads the payment snapshot, compares the rate part's payer stop
  with the same shared assertion the VM buyer's stop uses, and holds the setup part kept
  by the seller as its lane twin does

#### Scenario: The live stages serve both domains

- **WHEN** a VM and a bare-metal live module are collected
- **THEN** both declare shared live stages from the harness's helpers — the same stages
  where their options agree, a module whose option prices a setup charge the seller
  keeps adding the shared stage holding it kept — each adding only its domain's listing
  and purchase
  stages, and those stages identify the rate part by the deal's terms, after a setup part
  where the option prices one, failing a snapshot with a missing, extra or wrong-kind part

### Requirement: A dispute on a running rate deal is qualified in both compute lanes

Each compute lane MUST run, each on its own rate deal under the lane's `[charged, returned]`
declaration and labelled lane-double evidence, a seller's `delivery_end` filing ruled as
the dispute authority documents a mechanical ruling — a `stop` with `returned`, whose
reversal of the earnings since the end follows it, and a penalty, with no reverse of its
own — and a buyer's filing the storefront contests, ruled with basis `adjudicator` as the
rule system's `contested-payer-end` adjudicator rules it, with a `stop` with `returned`
and a reverse. Each MUST show
the storefront recording the authority's stop as an end classified `ruling` with no
filing, the payer's returns, the teardown, and, once the case closes, the seller's list
reading the deal `ended` with no open extension.

#### Scenario: A seller's filing on a rate deal is ruled

- **WHEN** the storefront's administrator ends a running on-demand deal and the double's
  rule rules the payee's filing with a stop and a penalty
- **THEN** the storefront records the authority's stop classified `ruling` with no
  further filing, the payer is returned the unstarted remainder and the reversed and
  penalised earnings, and after the case closes the seller's list reads the deal `ended`

#### Scenario: A buyer's contested case on a rate deal is ruled

- **WHEN** the buyer files on a rate deal, the storefront contests, and the
  `contested-payer-end` adjudicator's programmed ruling gives a stop with `returned` and a
  reverse
- **THEN** the storefront records the ruled end, the payer is returned what the ruling
  reverses, and after the case closes the seller's list reads the deal `ended`

#### Scenario: The bare-metal lane rules both

- **WHEN** the bare-metal lane runs the seller's filing and the buyer's contested case on
  whole-host rate deals
- **THEN** each shows what the VM lane's shows, through the bare-metal storefront's
  administrator end, the bare-metal buyer's commands and its teardown

### Requirement: VM guest isolation is proven on a real host

An external-topology module, `e2e_vm_guest_isolation`, MUST prove VM guest isolation on a configured real-provisioning target by extending the real VM scenario's two deals on one host, adding its stages while both guests run and the first holds a session with a liveness check, and sharing that scenario's teardown. It MUST belong to no default lane and MUST report a blocked skip without the target.

A VM target MAY state, at version 2, a `guest_isolation` section naming a harness-local operator route to the host — its address, port, user, and the path of a key the harness references and never copies — and MAY name two private destinations, `refused` and `listed`, neither of which needs to answer. The module MUST perform every host-side step through that route alone, running fixed operator code under `sudo -n`: restarting libvirtd, reloading UFW, reading the guest policy's chains and rule counters, planting a guest unconverged, and running the host kit's installed convergence command. Guest-side probes MUST run as fixed code in a guest through the shared SSH helper. A refusal of a host port, of a link-local destination, or of a private destination MUST count only when the matching policy rule's counter rose across the probe. A listed destination's forwarding MUST count only when its accept counter rose and, through the operator route, the guest's packet to it was seen leaving the host on the interface the host routes that destination through. The module MUST confirm from the policy's chain that the `listed` destination is admitted and the `refused` one is not.

The module MUST report, as made, failed, or unproven, each observation: guest-to-guest ARP, ICMP and TCP refused, directly and through the gateway (O1); an ARP claim of the other guest's address dropped while its buyer still reaches it, with the filter's parameters in the guest's live definition (O2); DHCP and DNS passing and another host port refused (O3); the link-local metadata address refused (O4); the unlisted private destination refused and the listed one admitted and seen leaving the host (O5); a buyer from a private address reaching their guest (O6); O3 to O5 holding after a libvirtd restart and after a UFW reload, with the policy's jumps first (O7); a guest planted unconverged — its live port isolation cleared and its saved definition stripped of the isolation and the filter — converged with its session's longest gap at most five seconds, its port isolated, its saved definition carrying both, and its probes of the other guest refused again (O8); and the filter the fixture detached live bound live again by the convergence (O9). O9 MUST be made only when the fixture detached the filter live and the filter is bound live afterwards; when libvirt refuses the fixture's live removal, or the convergence reports the filter waiting for the guest's next start while the guest's live definition does not name it, O9 MUST be unproven, naming the libvirt version, and MUST NOT be reported as made. A stage whose input the target does not name MUST skip naming it.

#### Scenario: The target names no operator route

- **WHEN** the module runs against a VM target with no `guest_isolation` section
- **THEN** every host-side stage skips naming `guest_isolation`, and every observation but O1 and O6 is unproven naming it

#### Scenario: A refusal the policy did not make

- **WHEN** a guest's connection to a private destination gets no answer while the matching drop rule's counter is unchanged
- **THEN** the stage fails rather than counting the refusal

#### Scenario: Buyers reach the guests through a relay

- **WHEN** the VM target's access is a relay
- **THEN** the stage observing a private-source buyer skips naming the route it lacks, and O6 is unproven

#### Scenario: A buyer's forwarded connection is masqueraded

- **WHEN** the VM target's access is direct and the guest sees its buyer's session from the host's own address on the guests' network
- **THEN** the stage observing a private-source buyer skips naming the masquerade that hides the buyer's address, and O6 is unproven rather than made

#### Scenario: A planted guest is converged

- **WHEN** the module clears the first guest's port isolation, filter and saved definition through the operator route and runs the convergence command
- **THEN** the first guest's session shows no gap over five seconds, its port is isolated, its saved definition carries the isolation and the filter, and its probes of the other guest are refused again (O8)
- **AND** O9 is made only if its filter is bound live again

#### Scenario: libvirt refuses the fixture's live filter removal

- **WHEN** the fixture cannot detach the first guest's filter live
- **THEN** it plants the cleared isolation and the stripped saved definition alone, O8 is judged as before, and O9 is unproven naming the libvirt version

#### Scenario: A listed destination's packet does not leave the host

- **WHEN** a guest probes the `listed` destination, its accept counter rises, and no packet from the guest to that destination is seen leaving on the interface the host routes it through
- **THEN** O5 fails rather than counting the destination as forwarded

### Requirement: The remaining rate rows are qualified on lane time

The compute lanes MUST run, each row on its own deal, under the shipped presets with a
default buyer and the lane's `[charged, returned]` declaration, with every lane timer
held, ruling programmed at the mediation double from the producer's published traces,
and labelled lane-double evidence:

- in both compute lanes: the buyer's end while the payment authority is unreachable,
  its stop journaled and retried under one key, its `end_delivery` receipt kept and its
  `delivery_end(cause=payer)` filed with it, billing running until the stop lands; the
  site's end of a lease the storefront has not heard of, the site's report held by
  event delivery while the buyer's `market end --end-now-regardless` files its case,
  then event delivery and servicing stepped and the site's earlier end recorded by the
  storefront, by the pushed report or its lease read, the
  storefront's payee revision ruled mechanically and netted, and the release proven
  apart; the buyer's earlier stop during a spot notice; the storefront's refusal of the
  on-demand notice `deals preempt` sends, naming `delivery_end`; a seller that never
  files, its storefront's loops held throughout, the buyer's stop and its case filed through the harness's
  dispute adapter being the whole remedy; and a contested case in which the storefront's
  `available` record and the buyer's watchdog observation both reach the case record;
- in the VM lane: a lost filing answer and a held ruling's resend on a rate deal, and
  earlier evidence after a filed end revised as the producer's trace rules it; an
  undelivered rate deal past its delivery deadline, filed at the Agreement's start and
  its return ruled; both orders of an activated deal never available; a late start and
  an end inside a period at the maximum term; a spot seller's emergency filing and the
  ends of the penalty's cap; and a case over a rate part already paid out, the filing
  accepted with the part `not_held` and no money moved.

A row that needs a setup part MUST run on a lane option whose clause prices a setup
amount, its lane storefront declaring `setup = true` in its lane configuration only: the
baseline's setup variant, the setup returned when a deal is never delivered or never
available, and the cap's end where the setup charge alone is held.

Where no published trace rules an effect in the state a row reaches it — the ruling's
stop on a part the payer stopped first, and a penalty on a delivered deal's setup charge
— the row's netted amounts are the mediation double's execution of the programmed effects
over the payments engine, and the row's module docstring, its README row and its
marker's description MUST say whether a live verification has qualified that effect
against the dispute authority, naming the one that has, and never describe the amounts
as taken from a trace.

#### Scenario: The site's report arrives after the buyer's case

- **GIVEN** a delivered rate deal, its storefront's loops and event delivery held
- **WHEN** the site terminates the lease, the buyer runs `market end
  --end-now-regardless`, the scenario steps one event-delivery cycle and then
  `deal-servicing`
- **THEN** the buyer's `delivery_end(cause=payer)` case is filed with the storefront's
  concurrence, the storefront records the site's earlier end, by the pushed report or
  its lease read, and files the payee's `delivery_end` for it as a new case, and the
  programmed revision ruling's stop returns what the payer's stop charged beyond the
  site's end, the Agreement's premature-stop penalty, the first on the Agreement, takes
  what the part still holds, and no second penalty is taken

#### Scenario: The seller never files

- **GIVEN** a delivered rate deal whose storefront's loops stay held until the remedy is shown
- **WHEN** the buyer stops at the payments double and files its case through the
  harness's dispute adapter, and an operator ruling is programmed
- **THEN** the payer is returned what the ruling reverses, and neither double records any
  event from the storefront after its billing start

#### Scenario: A setup charge is returned for a deal never delivered

- **GIVEN** an on-demand deal on the lane's setup-priced option whose delivery deadline
  passes undelivered
- **WHEN** the scenario sets lane time past the deadline, steps `deal-servicing` and the
  programmed ruling is applied
- **THEN** the storefront's filing says `delivered: false`, and the payer is returned the
  setup charge with the rate's earnings

### Requirement: Funds running out with the payment authority out of reach is qualified in both compute lanes

Each compute lane MUST run, each on its own delivered on-demand deal under the shipped presets with a default buyer, funds running out while the payment authority is out of reach: on a deal from a pool stating an unconfirmed-funding bound, the storefront ends delivery at the funded instant plus that bound with its classification pending, and the end resolves once the authority is readable again, once as an echo of the authority's `terms` stop and once, on a deal whose further reservation the scenario programmed before the outage, as the seller's failure with its `delivery_end(cause=payee)` filing; and on a deal from a pool stating none, the storefront serves on until a read succeeds. The payment authority MUST be put out of reach by the payments double's unavailable rule. Each row MUST reach its instants by setting lane time, never by waiting, and MUST be labelled lane-double evidence.

#### Scenario: The bound ends a deal whose funds ran out

- **GIVEN** a delivered on-demand deal from a pool stating 900 seconds, whose payer balance funds no period beyond the part's first reservation
- **WHEN** the scenario installs the payments double's unavailable rule, sets lane time 900 seconds past the funded boundary and steps `deal-servicing`, then removes the rule and steps `deal-servicing` again
- **THEN** the storefront first records the end at the funded boundary plus 900 seconds with its classification pending and tears the deal down, and then records the authority's `terms` stop at the funded boundary, classified exhaustion, which governs, with nothing filed

#### Scenario: The bound ends a deal that was funded

- **GIVEN** a delivered on-demand deal from a pool stating 900 seconds, whose further reservation the scenario programmed through a later instant before the outage, the storefront not having read it
- **WHEN** the scenario installs the unavailable rule, sets lane time 900 seconds past the funded boundary the storefront last read and steps `deal-servicing`, then removes the rule and steps `deal-servicing` again
- **THEN** the storefront's pending end resolves as the seller's failure and its `delivery_end(cause=payee)` filing is journaled

#### Scenario: A pool stating none serves on

- **GIVEN** a delivered on-demand deal from a pool stating `none`
- **WHEN** the scenario installs the unavailable rule, sets lane time well past the funded boundary and steps `deal-servicing`
- **THEN** no end is recorded and the deal is still delivered

### Requirement: The account login runs in the VM lane against the account double

The VM lane MUST run `e2e_account_login` against the account double, whose refresh token grant MUST rotate the refresh token and refuse a superseded token with `invalid_grant` at any time, revoking nothing when it is presented within a reuse grace its configuration states, an instant at the grace's end included, and revoking the session's refresh token and writeback tokens when it is presented past that grace, as the hosted account service does. The scenario MUST log a buyer in by the authorization code grant, its browser step taken by a harness command the `BROWSER` environment variable names, which follows the authorization endpoint's redirects to the CLI's loopback listener. On that login's session it MUST refresh through the CLI's certificate source, show the new refresh token stored and the next refresh succeed, and, once lane time passes the `iat` of the certificate the rotating refresh issued plus the grace and the clock bound the lane's profile states, show the superseded token refused `invalid_grant` and then the session's current refresh token, read from the profile, refused `invalid_grant`, the session revoked; the superseded token MUST be presented first. It MUST then log the same account in again by the device grant, opening a fresh session, approving its user code through the double's control in a stage of the lane's alone. After each login it MUST hold the account-bound profile and the actual sign-in grant certificate, read from the owner-only cache that login populated, to the assertion it shares with the live verification of the account login: the profile bound to the issuer and the account, its key reconciling with the certificate's `sub` and `cnf.jkt`, the certificate's claims, and the certificate verifying against the issuer entry the lane's registries pin. It MUST make signed reads at the lane's registry carrying the certificate, one with the cached certificate's signature broken refused with `account_certificate_refused`. It MUST then run `market logout` on the device-grant login's session, which no superseded-token probe has touched, and show the revoked refresh token refused through the CLI's own client. The rotation, logout and login stages MUST be the stages the live verification runs, sharing their bodies.

#### Scenario: The lane logs in by both grants

- **WHEN** the VM lane runs `e2e_account_login`
- **THEN** the code-grant login creates the account-bound profile, the device-grant login of the same account replaces the session's refresh token while preserving the profile metadata and key, and each passes the shared login assertion with its own sign-in grant certificate

#### Scenario: The lane rotates on one session and logs out on another

- **WHEN** the scenario refreshes on the code-grant login's session, refreshes again, passes the grace on lane time and presents the superseded token, then logs in by the device grant and logs out
- **THEN** the second refresh succeeds with the rotated token, the superseded token is refused `invalid_grant` and so is the session's current token, and after logout the device-grant session's revoked token is refused

#### Scenario: A second refresh presents the superseded token

- **WHEN** the scenario's second refresh presents the token the first refresh superseded rather than the stored replacement
- **THEN** the account double refuses it with `invalid_grant` and the rotation stage fails

### Requirement: The account login is verified live against a prepared topology

`e2e_account_login_live` MUST extend `e2e_account_login` in the live verification form against a hosted account service, on wall time, in no lane, run by a deployment through `make -C e2e-tests test-module`. It MUST make five observations. Four MUST run through the stages it shares with its lane twin, in the twin's order: the code-grant login and the device-grant login, each passing the shared login assertion with the actual sign-in grant certificate's `sub` the topology's test account and the buyer's `[Account]` naming no CA bundle; rotation on the code-grant login's session, a refresh storing a new token, the next refresh succeeding, and, once the reuse grace and the clock bound the topology states have passed after the `iat` of the certificate the rotating refresh issued, reached as an instant the issuer recorded, the superseded token refused `invalid_grant` and then the session's current token refused `invalid_grant`, the session revoked; and logout on the device-grant login's session, the revoked token refused. The fifth, the web client, has no lane twin and MUST be a stage of the live module alone: from a file the topology names holding a version 3 request the hosted web client signed for the test account and the market authority's signed answer, which the topology attests is the answer to that request, the request verifying offline under exactly the CLI's written-back principal with role `buyer` and no `account`, and the answer verifying under exactly the authority the run names, among the request's audience, with a 2xx status and the request's request ID. It MUST run no registry stage. It MUST NOT approve a login itself: a login the topology's approval policy does not approve within the run's bound MUST be a blocked skip naming that policy. A missing provenance setting or web-client evidence file MUST be a blocked skip naming it, and a missing required setting MUST fail the module naming it. Its topology requirements MUST be stated in prose beside its description in `e2e-tests/README.md`, naming no infrastructure: the approval policy for the test client by both grants, the issuer entry the deployment's registries pin, the test account, the reuse grace, how far the account service's clock may trail the runner's, the web client's evidence file, the authority it addresses and the pairing of its answer with its request, and one SCM revision across the deployed services, the CLI under test and the web client's corpus. Its evidence MUST be labelled live with the source revision, the target's alias and opaque labels of the account service's and the web client's builds.

#### Scenario: The hosted service answers as the double did

- **WHEN** the live module logs in by both grants, rotates, logs out and verifies the web client's records against a topology meeting its requirements, every account-service output agrees with the shared assertions, and the web client's records pass the live module's own checks
- **THEN** each of the five observations is made, and no registry stage runs

#### Scenario: The hosted certificate differs from the expectation

- **WHEN** the hosted account service issues a certificate whose `exp` lies other than 1800 seconds after its `iat`, or that no key of the pinned issuer entry verifies
- **THEN** the login observation fails naming the field and both values

#### Scenario: The hosted service does not revoke on reuse

- **WHEN** the live module presents the superseded refresh token past the reuse grace and the hosted account service then accepts the session's current token
- **THEN** the rotation observation fails, naming the session as not revoked

#### Scenario: The topology approves no login

- **WHEN** no approval policy approves the test client's device authorization within the run's bound
- **THEN** the device-grant login is a blocked skip naming the approval policy, and its observation is unproven

#### Scenario: The web client's request was signed by another key

- **WHEN** the web client's request record verifies only under a principal other than the CLI's written-back key, or carries an `account`
- **THEN** the web client observation fails
