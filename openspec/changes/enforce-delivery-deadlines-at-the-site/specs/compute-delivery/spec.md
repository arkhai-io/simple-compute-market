## MODIFIED Requirements

### Requirement: Delivery commits the Agreement window

Every commit and recovery MUST use the Agreement's `start_utc` and `start_utc + duration_seconds` under the same reservation identity. Delivery MUST NOT substitute the current time for a start or a default for a duration; missing or conflicting timing MUST be repair-required without replacing an existing resource. Late settlement MUST shorten service and MUST NOT move the end. Every commit MUST also carry the deal's accepted `delivery_deadline_seconds` as end service's delivery record holds it, in both domains through the one commit step, and MUST omit it where the record holds none. A commit MUST NOT carry the deal's commitment instant.

#### Scenario: Settlement completes late

- **GIVEN** an Agreement from 12:00 through 14:00
- **WHEN** settlement completes at 12:30
- **THEN** both domains commit 12:00 through 14:00, on the first attempt and on every retry

#### Scenario: Recovery lacks timing

- **WHEN** an unfinished delivery has no valid accepted start or duration
- **THEN** it is repair-required with its recorded resource, not a replacement or a guessed hour

#### Scenario: A deal accepted a delivery deadline

- **WHEN** delivery commits a deal whose delivery record holds an accepted deadline of 1800 seconds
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
