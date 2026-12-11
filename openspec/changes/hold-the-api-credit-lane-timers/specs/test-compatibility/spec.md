## MODIFIED Requirements

### Requirement: Scenarios hold shared services for the whole module

Every end-to-end scenario module a pipeline lane selects MUST hold its lane's timers for
the whole module. A compute pipeline lane's are its storefront lifecycle loops,
provisioning's fulfillment convergence, its lease watchdog, its event delivery, its
capacity-reservation watchdog, and the lifecycle loops of every registry the lane runs —
the RFQ deadline worker, the introduction retention sweep and introduction
re-encryption; a module the VM lane selects MUST also hold Alice's storefront loops and
Alice's provisioning timers. The API-credit lane's are its storefront's lifecycle loops
and the lifecycle loops of every registry the lane runs. A lane's selection is its
marker expression, not its directory; a module no lane selects is outside this rule, and
so is a module under `scenarios/core/`, which reaches only the dev chain and messages no
storefront or provisioning service. Each hold MUST be the lane's hold fixture, built on
one shared helper per pause kind, taken before the module's first stage, waiting until
each held loop reports itself paused at its gate, and released in a finaliser whatever
the module's outcome, after the module's other cleanup. A stage MUST assert a hold and
MUST NOT pause or resume a service itself. A stage that needs a site's report or release
to reach its storefront MUST step event delivery, not wait for it. Source checks MUST
refuse a scenario or stage that calls a pause route directly, and a module this rule
covers whose resolved fixtures lack one of its lane's holds. Every lane that holds MUST
use the same mechanism.

#### Scenario: The lane's registries run their loops

- **WHEN** a module a pipeline lane selects runs against a lane whose registries run the
  RFQ deadline worker, the introduction retention sweep and re-encryption
- **THEN** each registry's loops report themselves paused at their gate for the whole
  module, and resumed when it ends

#### Scenario: A deal scenario fails part-way

- **WHEN** a VM or bare-metal deal scenario fails in a stage after its storefront's loops
  and the lease watchdog were held
- **THEN** both are resumed when the module ends, and the next module finds them running

#### Scenario: An API-credit module runs

- **WHEN** a module the API-credit lane selects runs
- **THEN** the credits storefront's lifecycle loops and both lane registries' loops report
  themselves paused at their gate before its first stage, and running after it ends,
  whatever its outcome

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

#### Scenario: An API-credit-lane module omits a hold

- **WHEN** the resolved fixtures of a scenario module the API-credit lane selects lack
  the lane's storefront or registry-loops hold
- **THEN** the source check fails, naming the module and the missing hold

#### Scenario: A release reaches the storefront by a step

- **WHEN** a stage ends a lease at the site and then reads the storefront's release
- **THEN** it steps one event-delivery cycle between the two, and the release is read once

#### Scenario: A module no lane selects

- **WHEN** a scenario module in a lane's directory is selected by no pipeline lane, such
  as one run by hand against a real host
- **THEN** the hold check does not require its lane's holds of it

#### Scenario: A lane selects a module outside its directory

- **WHEN** a lane's marker expression selects a scenario module outside the lane's
  directory
- **THEN** the hold check requires the lane's holds of it, unless it is a chain-only module
  under `scenarios/core/`, such as the Alkahest escrow codec module the VM lane selects
