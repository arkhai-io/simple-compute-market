## ADDED Requirements

### Requirement: A paid-term mandate's once part ends at the latest end its term can reach

For an Agreement under the paid-term rule, the payments kit MUST derive the prepaid `once` part's end as `ceil(approval expiry + readiness_seconds + duration_seconds)` for an immediate deal and `ceil(start_utc + duration_seconds)` for a scheduled one, with its hold after that end by the dispute window, and each buyer MUST re-derive it exactly before approval. An Agreement under the existing rule MUST keep its existing derivation.

#### Scenario: An immediate paid-term mandate

- **WHEN** an immediate paid-term Agreement of 14400 seconds with a readiness allowance of 1800 seconds is accepted with an approval expiry 900 seconds after acceptance
- **THEN** its once part ends 17100 seconds after acceptance, and a buyer re-deriving it obtains the same end
