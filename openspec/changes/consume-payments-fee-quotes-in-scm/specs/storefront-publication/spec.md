## MODIFIED Requirements

### Requirement: Publication derives all ready settlement options

A storefront MUST preflight every enabled installed settlement registration and derive deterministic listing options from every ready mechanism in configured priority order and the seller's validated settlement publication clauses. A clause MUST NOT make a disabled or unready mechanism publishable. One unready mechanism MUST be suppressed with an operator-visible sanitized blocker while ready peers remain publishable. When a ready mechanism refuses an option while it is being built, publication MUST refuse that option alone and report it, every other option remaining publishable. The refusal MUST be mechanism-neutral, carrying a reason code and whether the mechanism is ruled out by configuration or unknown because a dependency's answer could not be had. If no enabled ready mechanism has a valid publication clause, no option is derived: a VM or bare-metal candidate MUST be refused as "A compute candidate with no settlement option yields no listing" requires, and an API-credit listing MUST NOT be created; neither MAY mutate accepted negotiations or active settlement state.

#### Scenario: Arkhai payments is unready and Alkahest is ready

- **WHEN** both have publication clauses but payments configuration is unready
- **THEN** the storefront publishes the Alkahest option, omits the Arkhai payment option, and reports the mechanism blocker without provider detail

#### Scenario: A mechanism cannot verify its option beside a ready one

- **WHEN** a VM listing carries Arkhai payments and Alkahest options and the payments approval-term limit cannot be read
- **THEN** the listing is published with the Alkahest option alone, the refusal is reported, and the payments option returns on the first cycle that reads the limit, under the same listing identity

#### Scenario: Readiness returns after publication

- **WHEN** a previously suppressed mechanism becomes ready and its publication clause remains valid
- **THEN** reconciliation may add its deterministic option without changing listing identity or any already accepted Terms

#### Scenario: Clause names a disabled mechanism

- **WHEN** seller publication input names a mechanism whose typed configuration is disabled
- **THEN** publication rejects that clause without using it as an implicit enablement override

#### Scenario: No mechanism is ready for one candidate

- **WHEN** one VM pool's override names only an unready mechanism while another pool's clauses name a ready one
- **THEN** the first pool's candidates are refused, the second's publish, and no accepted negotiation or settlement state changes

### Requirement: A compute candidate with no settlement option yields no listing

VM and bare-metal publication MUST refuse a candidate, whatever its backing, whose
payload carries no settlement option and no accepted escrow, through a typed refusal
recorded with the candidate's site, pool, and source resource; a candidate left with no
admissible clause MUST be refused the same way. When the candidate's listing is open, each
mechanism of the candidate's admissible clauses — its pool's override, or the configured
clauses where it has none, after admissibility for its backing — MUST be classified from
the refusal's readiness blockers and option refusals, and a mechanism outside them MUST NOT
be classified:
ruled out by configuration when the storefront's configuration excludes it or it reports
any configuration blocker, and unknown when every blocker it reports is a reachability
blocker. A ready mechanism whose options were all refused while being built MUST be
classified unknown when any of those refusals says so, and ruled out by configuration
otherwise. When every mechanism is ruled out by configuration, or no clause is configured,
the listing MUST be closed through reconciliation as `no_settlement_option` and MUST
reopen under the same identity on the first cycle whose payload builds again; when any
mechanism is unknown, the listing MUST be held, keeping its last-published terms. A
payload failure other than this refusal MUST leave an open listing as it is.

#### Scenario: An unbacked candidate's origin has no contact

- **WHEN** an unbacked candidate's only admissible mechanism is contact exchange and its
  origin site has no configured contact
- **THEN** no listing is derived, and the site's derivation records a refusal naming the
  candidate's pool and resource

#### Scenario: An open listing loses its last option to configuration

- **WHEN** an open bare-metal listing's only configured mechanism becomes unready for a
  configuration blocker
- **THEN** the listing is closed as `no_settlement_option`, and it reopens under the same
  listing identity once a cycle builds its payload again

#### Scenario: An open listing's mechanism is unreachable

- **WHEN** an open VM listing's only mechanism is unready because its chain cannot be
  reached
- **THEN** the listing stays open on its last-published terms and the site's derivation
  records a hold

#### Scenario: An unreachable mechanism beside one ruled out by configuration

- **WHEN** an open listing published with only an Alkahest option loses it because its
  chain cannot be reached, while a contact-exchange section is configured with no contact
  for the listing's origin
- **THEN** the listing is held on its last-published terms, not closed

#### Scenario: A mechanism with both kinds of blocker

- **WHEN** an open listing's only mechanism is unready for a missing oracle and its chain
  cannot be reached
- **THEN** the listing is closed as `no_settlement_option`

#### Scenario: An unreachable mechanism the candidate could never publish

- **WHEN** an open unbacked bare-metal listing's only admissible mechanism, contact
  exchange, is configured away while Alkahest's chain cannot be reached
- **THEN** the listing is closed as `no_settlement_option`, not held

#### Scenario: A pool override leaves no admissible clause

- **WHEN** an open unbacked bare-metal listing's pool override names only a mechanism
  bare metal fulfils through capacity
- **THEN** the candidate is refused as having no settlement option, and the listing is
  closed as `no_settlement_option`

#### Scenario: A payments-only listing cannot verify its limit

- **WHEN** an open VM or bare-metal listing's only mechanism is Arkhai payments and its approval-term limit cannot be read
- **THEN** the listing is held on its last-published terms, and the report names the mechanism and the failed read

#### Scenario: A read limit refuses the only option

- **WHEN** an open listing's only option states an approval term above a limit the storefront read
- **THEN** the listing is closed as `no_settlement_option`, and it reopens under the same identity once a cycle builds its payload again

#### Scenario: A payload fails for another reason

- **WHEN** building an open listing's payload raises an error that is not the
  no-settlement-option refusal
- **THEN** the failure is reported and the listing is left as it is

### Requirement: API-credit listing creation waits for or names an unreachable mechanism

An API-credit storefront's configured seed listing MUST be created by a lifecycle loop
step, never during startup: the step MUST wait while the credits service cannot be
reached or a mechanism the seed's clauses use is unknown, by its readiness or by a refusal
of its option, MUST stop after logging once on
a configuration failure, and MUST stop once the listing exists. A create request refused
only because a mechanism is unknown MUST answer 503 naming the unreached mechanism, and a
create refused for configuration MUST answer 400 with its blocker or refusal codes. A
create that can publish another mechanism's option MUST succeed without the unknown one,
and the listing keeps the options it was created with.
The storefront CLI's listing commands MUST act through the running storefront's routes and
MUST NOT build the storefront's services or open its database in their own process.

#### Scenario: A storefront starts with its dependencies up

- **WHEN** an API-credit storefront with a configured seed starts while its chain and its
  credits service answer
- **THEN** the seed listing is published once its chain's first probe succeeds

#### Scenario: A storefront starts with its chain down

- **WHEN** an API-credit storefront with a configured seed starts while its chain cannot
  be reached, and the chain later answers
- **THEN** no seed listing is created while the chain is unreachable, and it is published
  after a probe reaches the chain, without a restart

#### Scenario: An operator creates a listing before the chain is reached

- **WHEN** an operator creates an API-credit listing whose only mechanism is Alkahest
  before any probe has reached its chain
- **THEN** the storefront answers 503 naming Alkahest's unreached chain, and the same
  request succeeds once a probe reaches it

#### Scenario: An operator publishes through the CLI

- **WHEN** an operator runs the storefront CLI's publish command
- **THEN** the listing is created by the running storefront through its create route, and
  the command fails naming the storefront when it cannot be reached

#### Scenario: The seed cannot verify the payments limit

- **WHEN** an API-credit seed uses Arkhai payments and Alkahest and the payments approval-term limit cannot be read
- **THEN** no seed listing is created, and it is published with both options after a read succeeds, without a restart

#### Scenario: An operator creates a payments-only listing while the limit cannot be read

- **WHEN** an operator creates an API-credit listing whose only mechanism is Arkhai payments and the limit read fails
- **THEN** the storefront answers 503 naming Arkhai payments, and the same request succeeds once a read succeeds

#### Scenario: An operator creates a mixed listing while the limit cannot be read

- **WHEN** an operator creates an API-credit listing using Arkhai payments and Alkahest and the limit read fails
- **THEN** the listing is created with the Alkahest option alone, and the failed read is reported
