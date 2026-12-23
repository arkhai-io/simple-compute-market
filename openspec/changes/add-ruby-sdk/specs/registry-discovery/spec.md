## ADDED Requirements

### Requirement: Ruby consumers can discover listings independently

A Ruby application SHALL be able to install the SDK and use the registry
descriptor, filter specification, listing search and listing detail through
the shared discovery contract without running another language's SDK. The
consumer SHALL be able to identify which registry supplied a result.

#### Scenario: A Ruby consumer follows a listing from search to detail

- **WHEN** an application using the installed gem selects a listing from a page returned by its approved registry and requests that listing's detail
- **THEN** the client returns the verified detail for that identifier and retains the source registry
- **AND** the application can distinguish the page length from the total number of matches

#### Scenario: A response fails verification

- **WHEN** the application receives a reply that fails the registry's response verification rules
- **THEN** the Ruby client reports a verification failure without returning the unverified listing as a result
