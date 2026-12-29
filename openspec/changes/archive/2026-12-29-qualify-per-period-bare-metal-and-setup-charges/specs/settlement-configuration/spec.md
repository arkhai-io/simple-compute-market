## ADDED Requirements

### Requirement: An option's dispute window comes from its clause or its authority's entry

A payments clause's `dispute_window_seconds` and `case_hold_max_seconds` MUST be taken as one pair. A clause stating a window MUST give the option its own pair, the case hold unbounded where the clause states none; a clause stating no window, whether the key is absent or null, MUST give it the pair of the entry of the authority the option names. A clause stating a case hold and no window MUST be refused. Where neither states a window, the option MUST be refused with a diagnostic naming the clause's key and the entry's, while the candidate's options under other mechanisms publish. The bounds on dispute timing MUST be checked on the resulting pair, whichever stated it. A stored clause that states a window MUST keep its meaning whatever an entry states.

#### Scenario: The clause states no window

- **WHEN** a payments clause states neither key and its authority's entry states a window of 1296000 seconds and no case hold
- **THEN** the option carries `dispute_window_seconds` 1296000 and `case_hold_max_seconds` null, checked against the authority's minimums and the option's delivery deadline

#### Scenario: The clause states its own window

- **WHEN** a payments clause states a window of 2592000 seconds and no case hold, and its authority's entry states both a window and a case hold
- **THEN** the option carries the clause's window and an unbounded case hold, and nothing from the entry's pair

#### Scenario: Neither states a window

- **WHEN** neither a payments clause nor its authority's entry states a window
- **THEN** the option is not published, and the diagnostic names both places a seller can state one

#### Scenario: A case hold has no window beside it

- **WHEN** a payments clause states `case_hold_max_seconds` and no `dispute_window_seconds`
- **THEN** the clause is refused, naming the missing window

### Requirement: Registries whose recommendations for one authority differ are reported

A storefront publishing through several registries offers an authority only where every registry's resolved entry for it is equal. Where registries recommend one authority, by its full identity, with entries that differ in any key, the storefront MUST warn when it resolves its authorities, naming the authority and the registries, and that a local entry for the authority settles it. It MUST NOT choose one registry's entry over another's.

#### Scenario: Two registries recommend different rule systems

- **WHEN** a storefront with no local entry publishes through two registries that recommend one authority with different `rule_system` values
- **THEN** it offers no option under that authority, and its log names the authority and both registries

#### Scenario: A local entry settles the difference

- **WHEN** the same storefront states its own entry for that authority
- **THEN** it offers options under its own entry through both registries, and warns of nothing

## MODIFIED Requirements

### Requirement: Dispute authorities are configured as preferences

`[[Dispute]]` entries MUST be ordered by preference, each naming one authority by `interface`, `origin`, `account` and `record_key`, with interface-owned `params` and a copy of its advertisement (payment mechanisms, minimum dispute window and case hold); an entry MAY be marked not offered or not accepted. An entry MAY state `rule_system`, the rule system of that authority the role's deals name, and `dispute_window_seconds` and `case_hold_max_seconds`, the window and case hold of a seller's options that state none of their own. Configuration MUST refuse a `rule_system` that is not a name the authority's contract admits, and a `case_hold_max_seconds` beside no `dispute_window_seconds`. No setting but an entry MAY state a rule system.

#### Scenario: A buyer prefers one authority

- **WHEN** a buyer lists two accepted authorities and a listing offers equal options naming each
- **THEN** the buyer selects the option naming its first entry

#### Scenario: A rule system's name is malformed

- **WHEN** a role's entry states `rule_system = "Mechanical Only"`
- **THEN** configuration is refused when it loads, naming the entry's key

#### Scenario: A local entry stands in for a recommendation

- **WHEN** a seller's own entry and its registry's recommendation name the same authority with different rule systems
- **THEN** the seller's entry is used whole, and its options name the seller's rule system
