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

### Requirement: End service keeps the earliest final request

End service MUST take attributed final requests from watched authority stops, dispute delivery rulings, verified site end reports and local delivery decisions, including buyer surrender and terminal settlement. It MUST retain the earliest T among the requests that echo no other: a request classified as an echo of a recorded end, naming it as its controlling end, is evidence of that end and MUST NOT be selected as the deal's end, whatever its instant. Local decisions MUST NOT claim payment completion; money moves only at the payment authority.

#### Scenario: A buyer tears down bare metal

- **WHEN** a bare-metal buyer sends `end_delivery` through the storefront
- **THEN** end service terminates the lease with the buyer as actor, the request is kept as evidence, and no payment command is sent

#### Scenario: A VM buyer ends delivery

- **WHEN** a VM buyer sends `end_delivery`
- **THEN** end service terminates the lease with the buyer as actor and the storefront's signed response acknowledges the end at that time

#### Scenario: An echo names an earlier instant than the end it echoes

- **WHEN** end service has recorded a deal's missed delivery deadline at 12:00 with its filing, and a site report of the same lease's activation lapse, timed on a clock behind the storefront's, names 11:59
- **THEN** the report is retained as an echo of the missed deadline, the deal's end stays 12:00 with cause `non_delivery`, and no second filing is journaled

### Requirement: The recorded end retains cause and source

End service MUST durably keep final requests with stable source identities, actors, causes, instants and evidence references, including superseded requests and echoes, and MUST expose the attribution of the request it keeps as the deal's end, the earliest that echoes no other, and physical progress through lifecycle reads. Earlier evidence received after teardown begins MUST NOT resurrect delivery or duplicate physical effects; financial correction MUST use the dispute authority, not a storefront financial-end record.

#### Scenario: A site reports an earlier end late

- **WHEN** a site report for 12:00 arrives after a 12:10 local end has already begun teardown
- **THEN** the recorded earliest end becomes 12:00 with the site's cause, both source records remain, teardown is not restarted, and any required `delivery_end(cause=payee)` filing is journaled

#### Scenario: Two causes have the same instant

- **WHEN** two final requests name the same earliest instant
- **THEN** both source records remain and replay selects the same attribution without changing the end instant

#### Scenario: An echo shares its controlling end's instant

- **WHEN** a site's release-failure report echoes its activation-lapse report at the same instant, and the failure's source identity sorts first
- **THEN** both source records remain and the lifecycle read attributes the end to the lapse

## ADDED Requirements

### Requirement: A site's activation-lapse report is classified by its cause and its phase

The compute-family classification of a site's `lease_ended` report MUST treat a report carrying the activation-deadline phase as an activation lapse only when it carries the activation-lapse cause: an echo where the storefront recorded its own delivery-deadline failure, whichever of the two instants is earlier, a seller failure where nothing was available and no earlier lawful end is recorded, and unclassified while a deal that is not once-only waits for its payment observation. A report carrying the activation-deadline phase under cause `release_failed` MUST be read as an echo of the end already classified, not as a second end.

#### Scenario: The site reclaims a lease the storefront never delivered

- **WHEN** a once-only deal with nothing available receives a site report with the activation-lapse cause and phase, and no earlier lawful end is recorded
- **THEN** end service classifies the end as a seller failure, an activation lapse

#### Scenario: A teardown fails after a lapse

- **WHEN** a site report with the activation-deadline phase and cause `release_failed` follows an activation-lapse report for the same lease
- **THEN** it is retained as evidence and no second end is classified

#### Scenario: A release fails at the site's claim

- **WHEN** a once-only deal with nothing available and no earlier lawful end receives, from one site transaction, an activation-lapse report and then a report with the activation-deadline phase and cause `release_failed`
- **THEN** end service classifies the first as a seller failure, an activation lapse, and retains the second as evidence of the same end

#### Scenario: A site's clock runs behind the storefront's

- **WHEN** the storefront has recorded a deal's missed delivery deadline, and then receives a site report with the activation-lapse cause and phase whose instant is earlier than that deadline
- **THEN** end service classifies the report as an echo of the recorded failure, the deal's end stays the missed deadline, and no second filing is journaled

### Requirement: A storefront acknowledges a lease-end report of a reservation outside its deals

A compute storefront MUST answer a lease-end report pushed by the reporting site's own service peer, for a reservation none of its deals holds, such as one an administrator reserved, by acknowledging it and recording nothing. It MUST NOT answer such a report with 404, which the site reads as a storefront that takes no lease-end reports and parks every later report to it with.

#### Scenario: An administrator's reservation is released

- **WHEN** a site releases a reservation an administrator made outside any deal and pushes its lease-end report to the storefront
- **THEN** the storefront acknowledges the report and records nothing, and the site's later reports to it are still delivered
