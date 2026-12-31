## MODIFIED Requirements

### Requirement: The mechanism owns the buyer's introduction commands

Starting an introduction from an accepted run, re-reading it, ending it, and re-delivering
it to the buyer's own sinks MUST have one implementation, owned by the mechanism as a buyer
command group that every domain buyer whose listings can settle by introduction mounts. The
mechanism MUST state the introduction operations it calls — the buyer's, the seller's and
the operator's — and own what is done around them, and the commands MUST reach the
storefront only through those operations, which its storefront's generated client supplies. A domain buyer MUST supply only its storefront
client, signed as the buyer and verifying responses against the seller's publisher set it
resolves, its run-recovery hook — how a recorded run is reloaded under that domain's
configuration and registry trust — and its buyer sinks, and MUST NOT carry a copy of the
start, read, end, deleted-outcome, or delivery handling, nor any introduction route, signed
operation, or wire model. The mechanism MUST NOT depend on a core role package or the
delivery capability to provide these commands; both arrive injected.

The mechanism MUST validate a request by its operation's request model before sending
it, refusing an invalid one without signing or sending anything; the storefront MUST
validate every request itself, whatever sent it.

Negotiating an introduction option opens a negotiation in the domain's own terms, so each
such domain buyer MUST also expose a command that negotiates exactly one advertised
rateless introduction option and records the accepted run in the shared run log, from
which the mechanism's commands recover it.

#### Scenario: A domain buyer mounts the introduction commands

- **WHEN** a domain buyer whose listings can settle by introduction is installed
- **THEN** its command surface offers negotiating an introduction option, starting
  the introduction, re-reading it with optional re-delivery, and ending it
- **AND** the start, read, end, and re-delivery behaviour is the mechanism's
  implementation, reaching the storefront through the storefront client it was given

#### Scenario: The storefront deleted the introduction's payloads

- **WHEN** a buyer starts or re-reads an introduction whose payloads the storefront
  deleted, through any domain buyer
- **THEN** the command reports the deleted outcome and exits successfully
- **AND** nothing is delivered

#### Scenario: A buyer offers a contact over the payload bounds

- **WHEN** a buyer starts an introduction with a contact payload of 17 entries
- **THEN** the mechanism refuses it before signing, nothing is sent, and
  the command reports a usage error naming the contact

#### Scenario: An over-bound start reaches the storefront by another sender

- **WHEN** a correctly signed start request whose contact payload breaks the bounds
  reaches the storefront without passing through the mechanism
- **THEN** the storefront refuses it and persists nothing

#### Scenario: A malformed obligation reference

- **WHEN** a read, an end, or an operator's deletion names an obligation reference that is
  not 64 lowercase hexadecimal characters
- **THEN** the mechanism refuses it before signing, and nothing is sent
- **AND** the same request reaching the storefront by another sender is refused as
  invalid before any introduction is looked up, while a well-formed reference naming no
  introduction keeps the absent-record outcome
