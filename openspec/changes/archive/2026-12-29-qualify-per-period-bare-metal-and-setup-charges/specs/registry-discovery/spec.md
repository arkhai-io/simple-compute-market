## MODIFIED Requirements

### Requirement: A registry may recommend dispute authorities

A registry's descriptor MAY list recommended dispute authorities in preference order, each with its `interface`, `origin`, `account`, `record_key`, `params` and a copy of its advertisement, and optionally the `rule_system`, `dispute_window_seconds` and `case_hold_max_seconds` a role's own entry may state. The registry MUST validate a recommendation as a role's configuration validates its own entry, refusing a malformed one when its configuration loads, and MUST serve only the optional keys its operator stated. The list MUST be operator-authored configuration, like the display name, and MUST NOT be built into registry code. A descriptor without the list MUST remain valid.

#### Scenario: An operator recommends an authority

- **WHEN** a registry operator configures one recommended dispute authority
- **THEN** the signed descriptor lists it with its identity and advertisement

#### Scenario: A registry recommends none

- **WHEN** a registry operator configures no recommended authority
- **THEN** the descriptor omits the list and stays valid

#### Scenario: A recommendation names a rule system

- **WHEN** a registry operator configures a recommended authority with a `rule_system` and a dispute window
- **THEN** the signed descriptor carries both on that authority, and a storefront relying on the recommendation publishes options naming that rule system, with that window where its clause states none

#### Scenario: A recommendation states none of the optional keys

- **WHEN** a recommended authority states no `rule_system`, `dispute_window_seconds` or `case_hold_max_seconds`
- **THEN** the descriptor omits the keys, and it carries no null in their place
