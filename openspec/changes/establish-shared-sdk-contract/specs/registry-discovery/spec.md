## ADDED Requirements

### Requirement: Discovery clients share a checked contract

SCM SHALL expose one language-independent description of registry discovery
derived from the registry's OpenAPI document, covering the descriptor, filter
specification, listing search and listing detail. SCM SHALL check this
description against the service and supply common protocol examples that
client packages can exercise independently.

#### Scenario: A partial page contains fewer listings than the total

- **WHEN** a registry returns ten listings out of seventeen matches
- **THEN** the shared contract check requires the response to report seventeen in `total_after_filter`
- **AND** the check fails if a new description omits that field or silently substitutes the page length

#### Scenario: Two registries publish the same listing

- **WHEN** two independent registry authorities return the same listing identifier in the shared examples
- **THEN** the examples retain both publications and identify which authority supplied each one
