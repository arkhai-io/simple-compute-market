## MODIFIED Requirements

### Requirement: Pushdown remains semantic rather than physical

Resource-query explanation MUST identify which canonical predicates are evaluated by the registry and which settlement constraints remain buyer-local. Declaring or compiling a predicate MUST NOT activate database indexing, change the registry HTTP route, or promise a physical execution plan. Any future indexed execution of listing filters MUST remain semantically equivalent under the separate measured activation contract. RFQ search, whose filters are narrowed in the database and decided by the filter evaluator as the buyer compute RFQs capability requires, is not indexed execution of listing filters and needs no measured activation.

#### Scenario: Query uses an unindexed filter

- **WHEN** a valid DSL comparison compiles to a declared filter whose `indexed` marker is absent or behaviorally inert
- **THEN** the registry evaluates it with current filter semantics and explanation makes no indexing claim

#### Scenario: RFQ search is narrowed without activation

- **WHEN** a seller searches RFQs with a filter while no measured activation of listing indexing exists
- **THEN** the registry narrows the search in the database and decides it with the filter evaluator, and listing queries are evaluated as before
