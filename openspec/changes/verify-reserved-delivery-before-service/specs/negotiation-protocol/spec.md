## ADDED Requirements

### Requirement: Acceptance states the paid-term mode and refuses an unpreparable start

When the accepted option carries the paid-term delivery term, acceptance MUST record the Agreement's `paid_term_start`: `verified_delivery` when the buyer requested no start or "now", and `start_utc` when it requested a start. A requested start earlier than the mandate's approval expiry plus the option's `readiness_seconds` MUST be refused at acceptance, before any mandate is returned, naming the earliest start the seller can meet. Acceptance of any other option MUST leave the Agreement without `paid_term_start`.

#### Scenario: A buyer asks for a start too soon

- **WHEN** a buyer accepts a paid-term option with a readiness allowance of 1800 seconds at 12:00, with an approval expiry of 12:15, asking to start at 12:30
- **THEN** the acceptance is refused naming 12:45 as the earliest start, and no mandate is returned

#### Scenario: A buyer asks for now

- **WHEN** a buyer accepts a paid-term option asking for no start
- **THEN** the Agreement's `start_utc` is the acceptance instant and its `paid_term_start` is `verified_delivery`
