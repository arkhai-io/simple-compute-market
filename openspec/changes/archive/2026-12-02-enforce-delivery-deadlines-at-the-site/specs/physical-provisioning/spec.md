## ADDED Requirements

### Requirement: The lease watchdog releases a lease the site reports due

The lease watchdog MUST act on the site's due read. Every transition the lease lifecycle makes out of `leased` for a lease it read as due — releasing it directly where nothing was dispatched, recording a release failure, or beginning to release it — MUST pass what the due read observed of the lease through the site authority port, and MUST be made before any provider effect of that transition. A lease whose transition the site refuses MUST be left untouched for a later cycle. A lease claimed at its activation deadline MUST follow the same release lifecycle and release guard as a lease claimed at its end, with provider calls outside the ledger's transactions. An activation deadline MUST NOT end a lease whose activation is recorded.

#### Scenario: A storefront stops before delivery

- **WHEN** an unactivated lease with nothing dispatched passes its activation deadline and the watchdog's release succeeds
- **THEN** the lease is released through the ordinary guarded path, needing neither a storefront nor a payment service to do so

#### Scenario: A storefront stops after activation

- **WHEN** an activated lease passes its activation deadline with its lease end still ahead
- **THEN** the watchdog does not release it

#### Scenario: A create is in flight at the deadline

- **WHEN** a lease is claimed at its activation deadline while its create operation is still in flight
- **THEN** the lifecycle adopts the create's result and completes teardown, and capacity is not freed ahead of proven release

#### Scenario: Activation lands between the due read and the release

- **WHEN** the watchdog reads an unactivated lease as due at its deadline, and the lease is activated before the lifecycle releases it
- **THEN** the site refuses the transition, no report or provider call is made, and the lease runs to its end

### Requirement: An activation lapse is reported as an intended lease end

The lease lifecycle MUST build the end context of a lease it claimed from what the due read observed: where the activation deadline made the lease due, the `lease_ended` report MUST state the activation-lapse cause, that deadline as its claimed deadline, and the phase naming the activation deadline; where the lease end made it due, it MUST state `expiry`, the end and phase `lease`. Where the deadline and the end are the same instant, the end MUST be reported. The report MUST state an intended end, as every `lease_ended` report does, and MUST NOT authorize a payment effect or be a prerequisite of the seller's `delivery_end` filing. A release failure recorded after a lapse claim MUST keep the lapse's phase under cause `release_failed`, and a failure recorded straight from `leased` MUST follow the lapse's own report, recorded in the same transaction, never stand in its place.

#### Scenario: The watchdog claims an activation lapse

- **WHEN** the watchdog's claim of an unactivated lease at its activation deadline succeeds
- **THEN** the site records one `lease_ended` report carrying the lapse's cause, the deadline and its phase
- **AND** capacity return is still reported separately, once release is proven

#### Scenario: The release fails at the claim

- **WHEN** the watchdog claims an unactivated lease at its activation deadline and the release decision is `UNRELEASABLE`
- **THEN** the site records the lapse's report, then a report with the lapse's phase under cause `release_failed`, and the lease is `release_failed`

#### Scenario: Deadline and end coincide

- **WHEN** an unactivated lease's activation deadline and its lease end are the same instant and the watchdog claims it
- **THEN** the report states `expiry` and phase `lease`

#### Scenario: No report has reached the storefront

- **WHEN** a deal misses its delivery deadline and no `lease_ended` report has reached its storefront
- **THEN** nothing the site provides makes the seller's `delivery_end` filing wait for one
