## MODIFIED Requirements

### Requirement: Setup returns by delivered for either cause

SCM MUST encode setup's once end at Agreement start and send delivered from retained availability/end evidence for either cause, not substitute site activation or elapsed time. It MUST leave setup reversal to the authority. The authority's delivered-based remedy is external context.

#### Scenario: Undelivered payer-caused end

- **WHEN** a buyer files a cause=payer claim on a deal whose resource was never available
- **THEN** SCM sends `delivered: false` from its retained availability evidence, not from site activation or elapsed time, and leaves setup's reversal to the authority
