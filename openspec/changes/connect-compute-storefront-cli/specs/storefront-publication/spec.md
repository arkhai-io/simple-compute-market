## MODIFIED Requirements

### Requirement: A compute candidate with no settlement option yields no listing

VM and bare-metal publication MUST refuse a candidate, whatever its backing, whose
payload carries no settlement option and no accepted escrow, through a typed refusal
recorded with the candidate's site, pool, and source resource; a candidate left with no
admissible clause MUST be refused the same way. When the candidate's listing is open, each
mechanism of the candidate's admissible clauses — its pool's override, or the configured
clauses where it has none, after admissibility for its backing — MUST be classified from
the refusal's readiness blockers, and a mechanism outside them MUST NOT be classified:
ruled out when the storefront's configuration excludes it or it reports any configuration
or authority blocker, and unknown when every blocker it reports is a reachability blocker.
When every mechanism is ruled out, or no clause is configured,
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

#### Scenario: An open listing loses its last option to an authority

- **WHEN** an open VM listing's only mechanism, Arkhai payments, becomes unready for an
  authority blocker, its connection service having signed that payouts are not ready
- **THEN** the listing is closed as `no_settlement_option`, and it reopens under the same
  listing identity once a cycle builds its payload again, subject to every publication
  approval control that applies to it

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

#### Scenario: A payload fails for another reason

- **WHEN** building an open listing's payload raises an error that is not the
  no-settlement-option refusal
- **THEN** the failure is reported and the listing is left as it is
