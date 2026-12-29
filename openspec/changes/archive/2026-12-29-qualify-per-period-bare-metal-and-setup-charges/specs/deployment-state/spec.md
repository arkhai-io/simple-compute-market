## ADDED Requirements

### Requirement: The bare-metal storefront chart ships a payments example offering on-demand and spot

The bare-metal storefront chart MUST ship, beside its Alkahest production example in its
chart directory's `examples/`, which the repository publishes and the chart's package
leaves out, a payments example values file whose storefront settles in `arkhai.payments.v1` in live
mode, declares rate servicing for `charged` and `returned` with a setup charge, states a
finite default listing horizon, and publishes an on-demand and a spot recurring clause,
each pricing a setup amount, whose payments clause sets `delivery_deadline_seconds` and a
dispute window covering that deadline plus the authority's minimum filing window. The
example MUST render, its rendered storefront configuration MUST pass the bare-metal
storefront's startup check, and it MUST set no injected time.

#### Scenario: The payments example is rendered

- **WHEN** the chart render tests render the bare-metal storefront chart with its
  payments example
- **THEN** the render succeeds and the bare-metal storefront's startup check accepts the
  rendered configuration

#### Scenario: The payments example publishes both recurring options with a setup charge

- **WHEN** the rendered example's configuration is loaded and its recurring clauses are
  derived against a representative dispute authority advertisement under the example's
  own default listing horizon
- **THEN** an on-demand and a spot option are published, each with the clause's setup
  amount, its delivery deadline, a dispute window covering it plus the authority's
  minimum filing window, and the `charged` and `returned` treatments, and no clause is
  refused

#### Scenario: The Alkahest example is unchanged

- **WHEN** the chart render tests render the bare-metal storefront chart with its
  Alkahest production example
- **THEN** it renders and passes the startup check as before, the payments example
  beside it altering none of its values

## MODIFIED Requirements

### Requirement: The VM storefront chart ships a production example offering on-demand and spot

The VM storefront chart MUST ship, in its chart directory's `examples/`, which the
repository publishes and the chart's package leaves out, a production example values
file whose agent settles
in `arkhai.payments.v1` in live mode, declares rate servicing for `charged` and
`returned` with no setup charge, states a finite default listing horizon, and publishes
an on-demand and a spot recurring clause whose payments clause sets
`delivery_deadline_seconds` and a dispute window covering that deadline plus the
authority's minimum filing window. The example MUST render, its
rendered storefront configuration MUST pass the storefront's startup check, and it MUST
set no injected time.

#### Scenario: The production example is rendered

- **WHEN** the chart render tests render the VM storefront chart with its production
  example
- **THEN** the render succeeds and the storefront's startup check accepts the rendered
  configuration

#### Scenario: The production example publishes both recurring options

- **WHEN** the rendered example's configuration is loaded and its recurring clauses are
  derived against a representative dispute authority advertisement under the example's
  own default listing horizon
- **THEN** an on-demand and a spot option are published, each with the clause's delivery
  deadline, a dispute window covering it plus the authority's minimum filing window, and
  the `charged` and `returned` treatments, and no clause is refused

#### Scenario: The production example withdraws rate servicing

- **WHEN** an operator removes the example's `rate_servicing` table
- **THEN** the storefront publishes no recurring option and continues servicing the rate
  deals it already holds

### Requirement: A storefront checks its mediation configuration from its own container

The VM, bare-metal and API-credits storefront CLIs MUST each offer `check-mediation --origin <authority>`, through one function of the mediation kit, which loads the storefront's configuration as the running storefront does, selects the dispute credential for the named authority, makes one authenticated read through the mediation kit with that credential's token and configured trust, then reads the authority's public description and compares it with the rule system the storefront's options under that authority would name, prints one JSON outcome containing no credential, and exits nonzero naming the failing step: configuration, credential, transport, the authority's refusal code, the registry whose recommendation it could not read, or the rule system. It MUST fail at the rule-system step where the authority does not hold the name, naming it and the default its cases would take; otherwise the outcome MUST state the rule system a case would take, the one named or the authority's default where none is, and whether its chain holds the mechanical rules, whose absence is not a failure. For an authority the storefront does not offer, the outcome MUST say so and state no rule system. Where the storefront takes the authority from a registry's recommendation, the check MUST read that registry as the running storefront does. It MUST fail at the configuration step where the description names another authority than the storefront's entry, `params` included. It MUST assert nothing else about either read's answer and MUST change no state at the authority, and publication MUST NOT depend on it. The VM storefront chart MUST offer a Helm test that runs it directly, not through the storefront's entrypoint, for an agent with a dispute credential and a named authority to check, with the storefront's image, configuration and secrets mounts, identity credential and CA bundle mount, rendered from the same chart definitions as the storefront Deployment, and without the storefront's data volume, health probes, or network-overlay capabilities and device. Helm validation MUST run each such test and count it passed only on its pod's own exit status of 0.

#### Scenario: The storefront can reach its dispute authority

- **WHEN** an operator or Helm validation runs `check-mediation` for the authority a configured storefront's dispute credential names
- **THEN** it prints an `ok` outcome naming the authority's origin and exits zero, whatever the authenticated read returned

#### Scenario: The copied credential names a CA file the pod lacks

- **WHEN** the dispute credential's `ca_bundle_path` names a file that is missing, unreadable or malformed
- **THEN** the check prints a `failed` outcome naming the configuration step, before any request, and exits nonzero

#### Scenario: The storefront does not trust the authority's certificate

- **WHEN** the credential's CA bundle does not cover the certificate the authority's origin serves, or the origin does not resolve
- **THEN** the check prints a `failed` outcome naming the transport step and exits nonzero

#### Scenario: The credential's token cannot be resolved

- **WHEN** the dispute credential names its token by a variable the storefront's environment does not set
- **THEN** the check prints a `failed` outcome naming the credential step, before any request, and exits nonzero

#### Scenario: The authority refuses the storefront's token

- **WHEN** the authority refuses the read, as for a token it does not accept
- **THEN** the check prints a `failed` outcome naming the refusal step with the authority's error code and exits nonzero

#### Scenario: The storefront names no credential for the authority

- **WHEN** no dispute credential in the storefront's configuration names the given origin
- **THEN** the check prints a `failed` outcome naming the configuration step and exits nonzero

#### Scenario: The authority does not hold the rule system

- **WHEN** the storefront's entry for the authority states a `rule_system` the authority's description does not list
- **THEN** the check prints a `failed` outcome naming the rule-system step, the name, and the default rule system its cases would take, and exits nonzero

#### Scenario: The rule system holds no mechanical rules

- **WHEN** the authority holds the rule system the storefront names, and no link of its chain holds the mechanical rules
- **THEN** the check prints an `ok` outcome naming the rule system and stating that it holds none, and exits zero

#### Scenario: The storefront names no rule system

- **WHEN** the storefront's entry for the authority states no `rule_system`
- **THEN** the check prints an `ok` outcome naming the authority's default rule system and whether it holds the mechanical rules

#### Scenario: The storefront no longer offers the authority

- **WHEN** the storefront holds a dispute credential for an authority that neither its entries nor its registries offer, and the authenticated read succeeds
- **THEN** the check prints an `ok` outcome stating that the storefront's options do not name the authority, and exits zero

#### Scenario: The recommending registry cannot be read

- **WHEN** the storefront has no entry of its own for the authority and its registry cannot be read
- **THEN** the check prints a `failed` outcome naming the registry step and exits nonzero, since the rule system its options would name is unknown

#### Scenario: A registry's recommendation is malformed

- **WHEN** the storefront has no entry of its own for the authority and its registry answers with a recommendation the storefront cannot read
- **THEN** the check prints a `failed` outcome naming the registry step and that registry, not the storefront's configuration, and exits nonzero

#### Scenario: The entry is not the authority's

- **WHEN** the authority's description names another account, record key or `params` than the storefront's entry
- **THEN** the check prints a `failed` outcome naming the configuration step and exits nonzero

#### Scenario: A bare-metal or API-credits seller checks its authority

- **WHEN** an operator runs `check-mediation` through the bare-metal or the API-credits storefront's CLI
- **THEN** it makes the same reads and prints the same outcomes as the VM storefront's
