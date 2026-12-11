## MODIFIED Requirements

### Requirement: Setup returns by delivered for either cause

SCM MUST encode setup's once end at Agreement start and send delivered from retained availability/end evidence for either cause, not substitute site activation or elapsed time. It MUST leave setup reversal to the authority. The authority's delivered-based remedy is external context.

#### Scenario: Undelivered payer-caused end

- **WHEN** a buyer files a cause=payer claim on a deal whose resource was never available
- **THEN** SCM sends `delivered: false` from its retained availability evidence, not from site activation or elapsed time, and leaves setup's reversal to the authority

#### Scenario: A setup-bearing option is published on the seller's declaration

- **WHEN** a seller's rate-servicing declaration states `setup = true` and a recurring clause prices a `setup_amount`
- **THEN** the option is published with its setup part, held by no rule of this capability beyond the declaration `settlement-configuration` checks
