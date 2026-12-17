## MODIFIED Requirements

### Requirement: Delivery commits the Agreement window

Every commit and recovery MUST use the Agreement's `start_utc` and `start_utc + duration_seconds` under the same reservation identity, except a deal under the paid-term rule, as "An immediate paid-term deal's term runs from its verified instant" and "A scheduled paid-term deal is prepared before its start" state. Delivery MUST NOT substitute the current time for a start or a default for a duration; missing or conflicting timing MUST be repair-required without replacing an existing resource. Late settlement MUST shorten service and MUST NOT move the end of a deal under the existing rule. Every commit of a deal under the existing rule MUST also carry the deal's accepted `delivery_deadline_seconds` as end service's delivery record holds it, in both domains through the one commit step, and MUST omit it where the record holds none. A commit MUST NOT carry the deal's commitment instant.

#### Scenario: Settlement completes late

- **GIVEN** an Agreement under the existing rule from 12:00 through 14:00
- **WHEN** settlement completes at 12:30
- **THEN** both domains commit 12:00 through 14:00, on the first attempt and on every retry

#### Scenario: Recovery lacks timing

- **WHEN** an unfinished delivery has no valid accepted start or duration
- **THEN** it is repair-required with its recorded resource, not a replacement or a guessed hour

#### Scenario: A deal accepted a delivery deadline

- **WHEN** delivery commits a deal under the existing rule whose delivery record holds an accepted deadline of 1800 seconds
- **THEN** the commit carries 1800 seconds and no commitment instant, on the first attempt and on every retry

#### Scenario: A deal accepted no delivery deadline

- **WHEN** delivery commits a deal whose option carries no lifecycle terms
- **THEN** the commit carries no accepted deadline

#### Scenario: The site's deadline follows the deal's when the start has passed

- **GIVEN** a deal with an accepted deadline of 1800 seconds whose Agreement start has passed when delivery commits it, after its approval
- **WHEN** the site's clock is offset from the clock the delivery record's deadline is read on, ahead or behind
- **THEN** in real time the activation deadline the site records falls after the deadline the delivery record holds for that deal

#### Scenario: A future start bounds the site's deadline by the clocks' offset

- **GIVEN** a deal with an accepted deadline of 1800 seconds whose Agreement start follows the commit
- **WHEN** the site's clock is ahead of the storefront's by an offset within the stated clock bound
- **THEN** in real time the activation deadline the site records falls no more than that offset before the deadline the delivery record holds for that deal

### Requirement: A deal that starts later waits for its start

Capacity MAY be committed at settlement before the Agreement start. For a deal under the existing rule, dispatch, activation, billing start and disclosure MUST NOT happen before `start_utc`. For a scheduled deal under the paid-term rule, dispatch and verification MAY happen inside the preparation window the site admitted, and activation, billing start and disclosure MUST NOT happen before `start_utc`. Before a deal may act, `drive` MUST return `waiting` with the instant it may next act as its wake time — the start, or the preparation window's start — release the deal's convergence claim, and leave the deal to the domain's existing recovery worker, which MUST recheck admission when the deal is driven again.

#### Scenario: A forward reservation waits

- **WHEN** an Agreement under the existing rule starting at 12:00 settles at 10:00
- **THEN** the reservation is committed for 12:00 through 14:00 at 10:00 and nothing is dispatched
- **AND** at 12:00 the domain's worker drives the deal, admission passes and dispatch begins

#### Scenario: An end is recorded while a deal waits

- **WHEN** the buyer's end is recorded at 11:00 for a deal waiting for a 12:00 start
- **THEN** at 12:00 admission refuses and nothing is dispatched

#### Scenario: A scheduled paid-term deal is prepared, then opened at its start

- **GIVEN** a scheduled paid-term Agreement from 09:00 through 13:00 with a readiness allowance of 1800 seconds, settled the day before
- **WHEN** the domain's worker drives it at 08:30
- **THEN** it is dispatched and verified before 09:00, and nothing is activated, billed or disclosed before 09:00
- **AND** at 09:00 it is activated and disclosed, and its paid term is 09:00 through 13:00

## ADDED Requirements

### Requirement: Delivery is verified at the deal's own endpoint before availability

After ready evidence and before activation, the compute delivery path MUST verify the deal through a verification port each compute storefront fills, against the authoritative endpoint already bound to the signed deal and its pinned allocation only. A pass MUST establish the recorded reservation and fulfillment, the SSH host by the host key provisioning pinned for that resource, the expected tenant user, the exact buyer public key from the signed provision terms by a `publickey` query carrying no signature answered as acceptable, and that the buyer's instructions are retrievable through the live, admitted credential read. The check MUST NOT add a seller key, ask for the buyer's private key, open a session, or record any credential. A failed check MUST leave the deal in progress and MUST NOT by itself establish non-delivery. A pass MUST NOT be presented as evidence of a GPU workload or of a buyer's login.

#### Scenario: The buyer's key is accepted at the deal's endpoint

- **WHEN** a VM deal's disclosed endpoint presents its pinned host key and accepts the buyer's signed public key for the tenant user
- **THEN** the check passes, and no seller key was added and no session was opened

#### Scenario: The buyer's key is not installed

- **WHEN** a bare-metal deal's endpoint answers that the buyer's public key is not acceptable
- **THEN** the deal is not recorded available and stays in progress, and no end is recorded on that failure

#### Scenario: The host key differs from the pinned one

- **WHEN** the endpoint presents a host key other than the one pinned for the deal's resource
- **THEN** the check fails and nothing is recorded as verified

### Requirement: The first pass is recorded as immutable evidence before activation and disclosure

The first pass MUST be journaled as one `delivery_verification` evidence item, classified `seller_assertion`, whose body is the exact bytes of its record — the negotiation, Agreement digest, reservation, fulfillment, endpoint, tenant user, host and buyer key fingerprints, the server's answer, the retrieval of the instructions and its instant — under a stable identity of the negotiation and fulfillment, before activation and disclosure. A retry with changed content MUST be refused. A failed attempt's latest reason MAY be kept on the domain's progress row and MUST NOT be evidence. Under the paid-term rule the pass's instant MUST be the deal's `available_at`; under the existing rule the check MUST NOT change the deal's availability, billing or end.

#### Scenario: An existing-rule deal gains evidence only

- **WHEN** a deal under the existing rule passes the check after provisioning reports it active
- **THEN** its evidence item is journaled, and its availability, billing start and end are what they would have been without the check

#### Scenario: A retried pass changes nothing

- **WHEN** the check passes again for a deal whose evidence item is already journaled
- **THEN** the journaled item and its instant are unchanged

### Requirement: An immediate paid-term deal's term runs from its verified instant

An immediate deal under the paid-term rule MUST commit an envelope from the Agreement start to the latest instant its term can reach, the commitment's latest instant plus its readiness allowance plus its duration. After its evidence is journaled, the path MUST truncate the lease to the verified instant plus `duration_seconds`, through the existing idempotent truncation, then activate and disclose. The deal MUST be verified within its readiness allowance after its commitment, or non-delivery is established at that instant.

#### Scenario: Delivery verified early in the allowance

- **GIVEN** an immediate paid-term deal of 14400 seconds with a readiness allowance of 1800 seconds, committed at 12:00:30
- **WHEN** it is verified at 12:07:12
- **THEN** its lease ends at 16:07:12, and the envelope's remainder returns to the site

### Requirement: A scheduled paid-term deal is prepared before its start

A scheduled deal under the paid-term rule MUST commit its signed window with a preparation window starting its readiness allowance before `start_utc`, MUST be verified before `start_utc`, and MUST be activated and disclosed at `start_utc`, keeping its signed start and end. Non-delivery MUST be established at `start_utc` when no pass is journaled by then.

#### Scenario: A scheduled deal is not ready at its start

- **WHEN** a scheduled paid-term deal has no journaled pass at its 09:00 start
- **THEN** non-delivery is established at 09:00 and its never-delivered filing is journaled, and nothing is activated or disclosed

### Requirement: A paid-term deal recovers without changing its evidence or term

A crash between a paid-term deal's evidence, truncation and activation MUST be recovered by the existing re-drive from the journaled evidence: truncation to the same end and activation of the same reservation MUST be repeated idempotently, and neither the evidence nor the paid term MAY change.

#### Scenario: A crash after the evidence and before truncation

- **WHEN** the storefront restarts after journaling an immediate deal's pass at 12:07:12 and before truncating its lease
- **THEN** the next drive truncates the lease to the verified instant plus the duration and activates it, and the journaled pass and its instant are unchanged
