## ADDED Requirements

### Requirement: Funds running out with the payment authority out of reach is qualified in both compute lanes

Each compute lane MUST run, each on its own delivered on-demand deal under the shipped presets with a default buyer, funds running out while the payment authority is out of reach: on a deal from a pool stating an unconfirmed-funding bound, the storefront ends delivery at the funded instant plus that bound with its classification pending, and the end resolves once the authority is readable again, once as an echo of the authority's `terms` stop and once, on a deal whose further reservation the scenario programmed before the outage, as the seller's failure with its `delivery_end(cause=payee)` filing; and on a deal from a pool stating none, the storefront serves on until a read succeeds. The payment authority MUST be put out of reach by the payments double's unavailable rule. Each row MUST reach its instants by setting lane time, never by waiting, and MUST be labelled lane-double evidence.

#### Scenario: The bound ends a deal whose funds ran out

- **GIVEN** a delivered on-demand deal from a pool stating 900 seconds, whose payer balance funds no period beyond the part's first reservation
- **WHEN** the scenario installs the payments double's unavailable rule, sets lane time 900 seconds past the funded boundary and steps `deal-servicing`, then removes the rule and steps `deal-servicing` again
- **THEN** the storefront first records the end at the funded boundary plus 900 seconds with its classification pending and tears the deal down, and then records the authority's `terms` stop at the funded boundary, classified exhaustion, which governs, with nothing filed

#### Scenario: The bound ends a deal that was funded

- **GIVEN** a delivered on-demand deal from a pool stating 900 seconds, whose further reservation the scenario programmed through a later instant before the outage, the storefront not having read it
- **WHEN** the scenario installs the unavailable rule, sets lane time 900 seconds past the funded boundary the storefront last read and steps `deal-servicing`, then removes the rule and steps `deal-servicing` again
- **THEN** the storefront's pending end resolves as the seller's failure and its `delivery_end(cause=payee)` filing is journaled

#### Scenario: A pool stating none serves on

- **GIVEN** a delivered on-demand deal from a pool stating `none`
- **WHEN** the scenario installs the unavailable rule, sets lane time well past the funded boundary and steps `deal-servicing`
- **THEN** no end is recorded and the deal is still delivered
