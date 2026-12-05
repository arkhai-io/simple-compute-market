## MODIFIED Requirements

### Requirement: Rate observations require verified authority state
The hosted adapter MUST consume the verified snapshot interface before interpreting start, funding, pending stop, stop, extensions, releaseAt or event sequence. It MUST expose per-part changes to lifecycle read/watch without treating a courtesy hint or a missing funding field as an authoritative stop ([`adversarial-design.md`, "A courtesy message carries no weight"](../../../../../../docs/guidance/engineering/adversarial-design.md#a-courtesy-message-carries-no-weight); [`adversarial-design.md`, "An authority speaks for its own records and nothing else"](../../../../../../docs/guidance/engineering/adversarial-design.md#an-authority-speaks-for-its-own-records-and-nothing-else)). A storefront MAY bound how long it serves past a funded instant only on the deadline of a verified observation it saved, and MUST NOT derive a funded instant, or any money figure, from a balance, an amount or a rate of its own.

#### Scenario: A pending stop survives the storefront
- **GIVEN** a verified authority pendingStop
- **WHEN** the storefront restarts after its effective time
- **THEN** adapter read exposes the authority's resulting stop and cause for end service
- **AND** no local payment-stop schedule is required

#### Scenario: The snapshot cannot be verified
- **WHEN** snapshot verification fails or its known sequence regresses
- **THEN** no rate state from it is used for billing, start admission or funding renewal

#### Scenario: The storefront bounds service on a verified funded instant
- **GIVEN** a rate deal whose last verified observation reported it funded through 12:00, its pool stating a bound
- **WHEN** the storefront decides whether its funded instant has passed unconfirmed
- **THEN** it compares that saved instant with its own clock, and reads no balance, amount or price
