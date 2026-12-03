# Compute Provisioning Contract Specification

## Purpose

Define the offering-mode-neutral, versioned caller contract for durable jobs, typed results and credentials, allocation-backed leases, fulfillment scheduling and acceptance, and deal-scoped lifecycle events.

## Requirements

### Requirement: Idempotent durable jobs

Job submission MUST be idempotent within allocation/action scope, and every submitted job MUST expose durable queued, running, succeeded, failed, or cancelled state with structured result or error evidence. Jobs are submitted by fulfillment providers on behalf of a fulfillment, not by callers of the contract. A job identity — a request's operation identity, or the reservation, action, and idempotency key a fulfillment provider submits under — stands for one job's content: a repeat with the same job parameters MUST return the original job, and a repeat with different parameters MUST be refused ([`adversarial-design.md`, "A retry is the same request"](../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)). The identity a provider submits under carries no job content of its own.

#### Scenario: Submission is retried

- **WHEN** a fulfillment provider repeats a job submission with the same operation identity
- **THEN** the job authority returns the original job identity and does not submit a second executor action

#### Scenario: A retried submission names different parameters

- **WHEN** a fulfillment provider repeats a submission under the same identity with different job parameters
- **THEN** the job authority refuses it, records no second job, and the original job is unchanged

#### Scenario: Job fails

- **WHEN** an executor action terminates with an error
- **THEN** job status exposes the offering mode, allocation and deal correlation, terminal error code/message, and any available logs reference

### Requirement: Typed result and credential envelopes

Terminal job results and credentials MUST identify the offering mode they were produced under and their own result or credential kinds, and MUST be validated by the domain's codec before they reach a fulfillment result.

#### Scenario: VM creation returns access credentials

- **WHEN** a VM create job succeeds with role-scoped credentials
- **THEN** the fulfillment result carries validated generic credential envelopes plus the VM-owned result payload

### Requirement: Allocation-backed lease control

The contract MUST support allocation-backed lease inspection, termination, retry release, and force release while retaining the lease's offering mode, its executor action target, and release evidence. It MUST NOT offer lease registration: commit records a lease's window, and provisioning its executor target when the allocation's fulfillment becomes active.

#### Scenario: Lease expires

- **WHEN** a lease reaches its end and executor release succeeds
- **THEN** the lease reaches released state and the corresponding site allocation becomes available exactly once

### Requirement: Fulfillment scheduling and acceptance

The shared client MUST expose `schedule_resource`, `begin_fulfillment`, `get_fulfillment_status`, and `get_fulfillment_result` as generic, offering-mode-neutral operations alongside lease control, since fulfillment scheduling and acceptance is domain-neutral kit behavior (see `openspec/specs/fulfillment/spec.md`), not a VM-specific concern requiring its own client package. A caller MUST schedule a resource before it can begin fulfillment for the same capacity reservation. Fulfillment is the only way a caller asks for delivery.

#### Scenario: Storefront schedules then begins fulfillment through the shared client

- **WHEN** a caller invokes `schedule_resource` and then `begin_fulfillment` for the same capacity reservation through the shared client
- **THEN** the second call succeeds using the resource the first call assigned, with no VM-specific type imported by the caller to do so

#### Scenario: Client is reused for bare-metal fulfillment

- **WHEN** a bare-metal caller uses the same shared client's fulfillment methods
- **THEN** it succeeds without importing VM-owned request or result models, matching the "Compute-owned caller contract" requirement `openspec/specs/physical-provisioning/spec.md` establishes for lease control

### Requirement: Deal-scoped lifecycle events

When a lease's release completes and its capacity returns to the site, the provisioner MUST notify the owning storefront through the storefront's capacity-released callback: a `service`-role signed request carrying the reservation ID, the site ID, and the release time when known. It MUST do so for each release its lease lifecycle makes, and for no release a caller asks of the site's own release route. Its request identity MUST be derived from a stable identity of that release, and its origin MUST be the instant that release was recorded, so a retried notification is an exact replay, and the provisioner MUST retry it from durable state until the storefront acknowledges it or refuses it outright, answering 400, 404 or 409; a refused notification is abandoned and holds back no later one. A 409 whose body code is `request_in_progress`, the storefront's first attempt at the notification still holding its lease, refuses nothing, and the notification is retried. The provisioner's internal lifecycle event, which carries the event identity, deal reference, and event kind, is not sent. Capacity release is the one fulfillment transition a provisioner pushes to a storefront; a storefront learns every other transition by reading the fulfillment.

#### Scenario: A reservation's capacity is released

- **WHEN** a lease's release completes and its capacity returns to the site
- **THEN** the owning storefront receives one capacity-released notification for the reservation, signed by the provisioner under the `service` role

#### Scenario: The storefront's acknowledgement is lost

- **WHEN** the provisioner sends a capacity-released notification and does not learn that the storefront acknowledged it
- **THEN** it resends the notification under the same request identity and origin, re-signed, and the storefront runs the notification again, which converges on the released reservation, and answers it signed, however long after the first attempt

#### Scenario: The storefront refuses a notification

- **WHEN** the storefront answers a capacity-released notification with 404, holding no such reservation
- **THEN** the provisioner abandons that notification and delivers the notifications after it

#### Scenario: The storefront still holds the notification's first attempt

- **WHEN** the storefront answers a capacity-released notification with a signed 409 whose body code is `request_in_progress`
- **THEN** the provisioner keeps the notification pending and resends it under the same request identity and origin until the storefront acknowledges it

#### Scenario: Provisioning succeeds

- **WHEN** an executor action progresses from accepted to usage-ready
- **THEN** no notification is sent, and the storefront observes the transition through the fulfillment's status

### Requirement: Explicit contract incompatibility

Clients and servers MUST reject unsupported major contract versions with actionable version information rather than coercing them through VM-specific or legacy shapes. The contract's major is 3, and every party MUST accept only major 3. A versioned contract is versioned rather than changed in place: a major-3 schedule response names its resource's host, and a major-3 lease has no `provisioning_failed` state. A major-2 schedule response names no host, which a caller comparing hosts would otherwise refuse as a conflict with its terms rather than by version. A provisioning service and the storefronts and clients that call it MUST therefore be upgraded, and rolled back, together.

#### Scenario: Old client calls new service

- **WHEN** a request uses an unsupported contract major version
- **THEN** the service performs no action and reports the supported version range

#### Scenario: A storefront calls a service that has not been upgraded

- **WHEN** a major-3 storefront schedules a resource through a service answering major 2
- **THEN** the storefront refuses the answer, naming the supported major, and begins nothing

### Requirement: A schedule response names the scheduled resource's host and machine

A schedule response MUST carry the `host_id` of the resource it scheduled, taken from that
resource's capacity declaration, and MUST omit it when the declaration names no host. The
resource's physical machine MUST be its `physical_host_id` in the response's top-level
attributes. A caller compares what was scheduled with what it sold from these, without
reading the declaration's publication settings.

#### Scenario: A whole host is scheduled

- **WHEN** a caller schedules a resource whose declaration names a host and a physical
  machine
- **THEN** the schedule response carries that `host_id`, and its top-level attributes carry
  that `physical_host_id`

#### Scenario: A resource with no host is scheduled

- **WHEN** a caller schedules a resource whose declaration names no host, from a pool whose
  provider needs none
- **THEN** the schedule response omits `host_id` and the schedule succeeds

### Requirement: A lease view shows when the lease was activated

The compute contract's lease view MUST carry a nullable `activated_at_utc`, the instant the site's activation recorded, null for a lease whose activation the site has not recorded. It MUST NOT default or infer the instant. Null on a lease that predates the site's activation column MUST NOT be read as evidence that the lease was not delivered. The contract MUST offer no operation that activates a lease: activation is written only through the site's capacity API.

#### Scenario: An activated lease is read

- **WHEN** a VM or bare-metal caller reads an activated lease through the shared client
- **THEN** the lease view carries the instant the site recorded, without the caller importing a VM-specific model

#### Scenario: A lease with no recorded activation is read

- **WHEN** a caller reads a lease the site has not activated, including one that predates activation
- **THEN** its `activated_at_utc` is null, not a default or another instant of the lease
- **AND** for a lease that predates activation, the null says nothing about whether it was delivered

#### Scenario: A caller looks for an activation operation on the contract

- **WHEN** a caller wants to activate a lease
- **THEN** no lease route of the compute contract accepts it, and the caller activates through the site's capacity API

### Requirement: A job view shows when its execution started and when it finished

The compute contract's job view MUST carry a nullable `execution_started_at`, the instant the job authority recorded that the job's execution was starting, null for a job whose execution has not started or that was recorded before the instant existed. It MUST carry a nullable `finished_at`, the instant the job authority recorded the job reaching a terminal status, null for a job not yet finished or recorded before the instant existed. It MUST NOT default or infer either instant. A client reading a service that does not report them MUST read null. Null `execution_started_at` on a job recorded before the instant existed MUST NOT be read as evidence that its execution never started.

#### Scenario: A job whose playbook ran is read

- **WHEN** a caller reads a job whose execution started
- **THEN** its view carries the instant the job authority recorded

#### Scenario: A job refused before its execution is read

- **WHEN** a caller reads a job that failed before its execution started
- **THEN** its `execution_started_at` is null, and its `finished_at` is the instant it failed

#### Scenario: A running job is read

- **WHEN** a caller reads a job that has not reached a terminal status
- **THEN** its `finished_at` is null

### Requirement: The job view carries the job's structured failure

`JobStatusResponse` MUST carry an optional `failure` holding the latest failed attempt's `code`, `message`, `retryable` and redacted `details`, and MUST keep `error` as the job's failure text. A client reading a service that does not report `failure` MUST read it as null.

#### Scenario: A failed job is read

- **WHEN** a client reads a job whose latest attempt failed with `cleanup_refused`
- **THEN** the view's `failure` carries that code, its message, whether it is retryable and its details, and `error` carries the failure text

#### Scenario: A job recorded before the failure was kept

- **WHEN** a client reads a job that failed before its service kept structured failures
- **THEN** the view's `failure` is null and `error` carries its text

### Requirement: A lease view shows the lease's activation deadline

The compute contract's lease view MUST carry a nullable activation deadline, the instant the site recorded at commit, null for a lease on which the site recorded none. It MUST NOT default or infer the instant. The field MUST be optional on the contract's current major, so a reader that predates it reads the view unchanged.

#### Scenario: A lease with a deadline is read

- **WHEN** a VM or bare-metal caller reads a lease the site committed with an activation deadline
- **THEN** the lease view carries that instant beside `activated_at_utc`

#### Scenario: A lease with no deadline is read

- **WHEN** a caller reads a lease whose commit carried no deadline to a pool that resolved none, or one committed before the site recorded deadlines
- **THEN** the view's activation deadline is null
