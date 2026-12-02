## RENAMED Requirements

- FROM: `### Requirement: A compute option's delivery deadline is its pool's, else its clause's`
- TO: `### Requirement: A compute option's delivery deadline is its clause's, capped at its pool's`

## MODIFIED Requirements

### Requirement: A compute option's delivery deadline is its clause's, capped at its pool's

A compute option whose mechanism has a lifecycle adapter MUST publish
`lifecycle.delivery_deadline_seconds`: the payments clause's configured
`delivery_deadline_seconds`, however the clause was resolved, never above the value the
composition's pool port gives for the candidate's site and pool; where the clause configures
none, the pool port's value. Both compute compositions MUST supply the port with the
delivery deadline the site projects for the pool, and MUST apply this rule through one shared
function on the once and the recurring path. The projected deadline's reader MUST distinguish
a positive whole number of seconds, absence, and a present value it cannot read — zero, a
negative, a string, a boolean or any other kind — which is not an omission: it MUST make the
pool unresolvable as an unreadable pool declaration does, so the storefront holds what it
derived for that pool, neither withdrawing nor refreshing it, and reports the problem through
publication's diagnostics, while the site's other pools publish. Where a clause's value is lowered to the pool's,
publication MUST report it through its diagnostics, naming the site, the pool, the mechanism,
the configured value and the value published. A compute option with neither MUST publish
without the term and with the diagnostic "a default buyer refuses this option: no delivery
deadline". On an option that publishes a delivery deadline, the adjudication's
`dispute_window_seconds` MUST be at least that deadline plus the authority's advertised
minimum window, and derivation MUST refuse such an option whose window is shorter, on either
path, by omitting that option alone, with a diagnostic, while the candidate's other options
publish.

#### Scenario: A clause states a deadline and the pool port gives none

- **WHEN** a payments clause configures `delivery_deadline_seconds` 1200 and the composition's pool port returns none
- **THEN** the published compute option carries `lifecycle.delivery_deadline_seconds` 1200

#### Scenario: The pool's value is above the clause's

- **WHEN** the pool port returns 1800 and the clause configures 1200
- **THEN** the published option carries 1200 and nothing is reported

#### Scenario: The pool port gives a deadline

- **WHEN** the pool port returns 900 and the clause configures 1200
- **THEN** the published option carries 900, so no commit is refused for asking more than the pool gives, and publication reports that the clause's 1200 was lowered to 900

#### Scenario: The clause states no deadline

- **WHEN** the pool port returns 1800 and the clause configures no deadline
- **THEN** the published option carries 1800

#### Scenario: The projected deadline cannot be read

- **WHEN** a site's projection carries `delivery_deadline_seconds` `"1800"`, a string, for one pool, and valid metadata for another
- **THEN** the first pool is unresolvable: its listing is held as last derived, and the cycle's diagnostics name the pool and its unreadable deadline, never publishing the clause's deadline uncapped
- **AND** the other pool's listing publishes

#### Scenario: The dispute window ends before the deadline can be filed on

- **WHEN** a compute option's deadline is 1200 seconds, the authority's minimum window 3600 and its `dispute_window_seconds` 4000
- **THEN** derivation refuses the option with "the dispute window ends before the delivery deadline can be filed on"

#### Scenario: A once-only option's window cannot cover the pool's deadline

- **WHEN** a candidate's once-only payments clause configures no deadline, the pool port returns 7200 and the clause's dispute window is shorter than 7200 seconds plus the authority's minimum
- **THEN** that option is omitted with `dispute_window_before_delivery_deadline` in the cycle's report, and the candidate's options under its other mechanisms still publish

#### Scenario: A once option with no deadline and a window short of the authority's minimum

- **WHEN** a candidate's once-only payments clause configures no deadline, the pool port returns none and the clause's dispute window is shorter than the authority's minimum
- **THEN** the whole candidate is refused as `payload_unbuildable`, since the per-option refusal covers only a window short of a published deadline
