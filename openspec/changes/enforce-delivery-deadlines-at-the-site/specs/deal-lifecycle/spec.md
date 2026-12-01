## RENAMED Requirements

- FROM: `### Requirement: The delivery deadline is the availability term the site or the clause sets`
- TO: `### Requirement: The delivery deadline is the availability term the clause sets within the site's ceiling`

## MODIFIED Requirements

### Requirement: The delivery deadline is the availability term the clause sets within the site's ceiling

`delivery_deadline_seconds` MUST be a positive integer: the seconds after the later of the commitment instant and the Agreement start within which the resource is available to the buyer, as the storefront's durable `available` record. A compute option whose mechanism has a lifecycle adapter MUST carry the deadline its settlement clause configures, which the seller's deal-servicing journal files non-delivery at, never above the delivery deadline its site's pool resolves; where the clause configures none, it MUST carry the pool's value; with neither, it MUST omit the term. The site's activation deadline is the seller's capacity safeguard, recorded from the site's own commit, and is not the buyer's deadline. A default buyer MUST refuse such an option without the term, unless explicitly opted out.

#### Scenario: A default buyer meets an option without a deadline

- **WHEN** a default buyer is offered a compute Arkhai payments option with no `delivery_deadline_seconds`
- **THEN** it refuses the option unless its operator has explicitly opted out

#### Scenario: A clause promises less than the site's ceiling

- **WHEN** a seller's clause configures 1200 seconds for a pool that resolves 1800
- **THEN** the option carries 1200 seconds, and the seller's journal files non-delivery at 1200 seconds after the later of the commitment instant and the Agreement start

### Requirement: Lifecycle terms are part of the selected option

The shared codec MUST own optional lifecycle terms beside price and schema-owned settlement parameters. The canonical option ID MUST include price, settlement and lifecycle, omitting lifecycle when absent. Compute delivery deadlines MUST follow the settlement clause's configured deadline, never above the delivery deadline the site's pool resolves, else the pool's value where the clause configures none, and MUST follow default buyer acceptance; bond MUST remain reserved until supported.

#### Scenario: A term changes the option ID

- **WHEN** a seller changes an option's dispute window and republishes
- **THEN** the option has a new option ID

#### Scenario: The delivery deadline is the site's

- **WHEN** a compute storefront publishes an option for a pool whose resolved `delivery_deadline_seconds` is 1800 and whose clause configures none
- **THEN** the option's `lifecycle.delivery_deadline_seconds` is 1800, and the site's activation deadline for a deal on it is 1800 seconds after the later of the site's commit and the Agreement start, which follows the deal's approval
- **AND** a clause configuring 3600 for the same pool yields an option carrying 1800, and a pool that resolves none yields an option carrying its clause's configured deadline, or, where the clause configures none, an option without the term, which the default buyer refuses

## ADDED Requirements

### Requirement: A site's activation-lapse report is classified by its cause and its phase

The compute-family classification of a site's `lease_ended` report MUST treat a report carrying the activation-deadline phase as an activation lapse only when it carries the activation-lapse cause: an echo where the storefront recorded its own delivery-deadline failure, a seller failure where nothing was available and no earlier lawful end is recorded, and unclassified while a deal that is not once-only waits for its payment observation. A report carrying the activation-deadline phase under cause `release_failed` MUST be read as an echo of the end already classified, not as a second end.

#### Scenario: The site reclaims a lease the storefront never delivered

- **WHEN** a once-only deal with nothing available receives a site report with the activation-lapse cause and phase, and no earlier lawful end is recorded
- **THEN** end service classifies the end as a seller failure, an activation lapse

#### Scenario: A teardown fails after a lapse

- **WHEN** a site report with the activation-deadline phase and cause `release_failed` follows an activation-lapse report for the same lease
- **THEN** it is retained as evidence and no second end is classified

#### Scenario: A release fails at the site's claim

- **WHEN** a once-only deal with nothing available and no earlier lawful end receives, from one site transaction, an activation-lapse report and then a report with the activation-deadline phase and cause `release_failed`
- **THEN** end service classifies the first as a seller failure, an activation lapse, and retains the second as evidence of the same end
