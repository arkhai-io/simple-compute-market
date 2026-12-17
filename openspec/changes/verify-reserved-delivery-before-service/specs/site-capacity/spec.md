## ADDED Requirements

### Requirement: A commit may admit a preparation window before the lease start

A commit MAY carry `preparation_start_utc`, before its `lease_start_utc`. The site MUST admit the reservation's capacity from that instant, MUST refuse activation before the lease start, MUST record the activation deadline at the lease start, and MUST show the preparation window on its reservation view and on the compute contract's `LeaseView`. The site's signed projection MUST state that it supports preparation windows. A commit without the field MUST behave as before.

#### Scenario: A scheduled deal commits a preparation window

- **WHEN** a storefront commits a reservation for 09:00 through 13:00 with a preparation start of 08:30
- **THEN** the capacity is held from 08:30, an activation at 08:45 is refused, and the activation deadline recorded is 09:00

#### Scenario: A commit without a preparation window

- **WHEN** a storefront commits a reservation without `preparation_start_utc`
- **THEN** the site anchors its activation deadline as it does today
