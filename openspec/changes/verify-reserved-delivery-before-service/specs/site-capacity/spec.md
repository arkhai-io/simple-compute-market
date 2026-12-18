## MODIFIED Requirements

### Requirement: Reserve replay is keyed by the deal's placement

Every reserve MUST carry `placement_key`, a required field of the reserve request beside `claim` and `deal_ref`, naming one placement: `<negotiation_id>:<placement>` for a deal's placements, and a key derived from the administrator's own request for an administrator reserve. A reserve without it MUST be refused as malformed with nothing written. An exact replay under a recorded key MUST return the recorded reservation in its current state, held, committed or released, and MUST NOT admit new capacity; a replay under the key that changes the claim, pool, site, offering mode, lease window or preparation start MUST be refused with nothing written ([`adversarial-design.md`, "A retry is the same request"](../../../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)). A recorded request MUST carry `preparation_start_utc` only where its reserve named one, so a request recorded before the field existed replays equal to itself.

#### Scenario: A lost reserve acknowledgement is replayed

- **WHEN** a storefront repeats a reserve under `neg-4c1e:settlement` after the first answer was lost
- **THEN** the site returns the reservation the first call created, and admits nothing new

#### Scenario: A replay changes the request

- **WHEN** a reserve under a recorded placement key asks for a different lease window
- **THEN** the site refuses it and writes nothing

#### Scenario: A replay drops the preparation start

- **WHEN** a reserve recorded with a preparation start of 08:30 is replayed without it
- **THEN** the site refuses it and writes nothing

#### Scenario: A legacy placement is replayed after the upgrade

- **WHEN** a reserve recorded by a site that predates preparation starts is replayed exactly after the upgrade
- **THEN** the site returns the recorded reservation

#### Scenario: A lapsed hold is replaced by another placement

- **WHEN** the reservation recorded under `neg-4c1e:hold` has expired and a reserve under `neg-4c1e:settlement` arrives
- **THEN** the site admits the settlement placement as a new reservation, and a replay under `neg-4c1e:hold` still returns the expired one

#### Scenario: A reserve names no placement

- **WHEN** a reserve request carries no `placement_key`
- **THEN** the site refuses it as malformed and admits nothing

### Requirement: Commit begins a lease once and never resurrects one

The first commit of a reservation MUST leave it `leased` with its window: the start named,
else the time of the commit, and the end named. A lease with no negotiated start therefore
begins at commit. Where the reservation's reserve recorded a window, a first commit naming a
window outside it MUST be refused as a conflict with nothing written, and a first commit of a
reservation recorded with a preparation start MUST name exactly its reserved lease start and
end. A repeated commit of a `leased` reservation MUST return it unchanged and
MUST NOT move its lease start or end, whatever window it names. Committing a reservation
MUST be refused when the reservation is `releasing`, `release_failed`, or `unmanaged`, and
MUST NOT change its state. A commit MAY name the deal it serves; an escrow it names MUST be
recorded where the reservation records none, on a repeated commit too, and MUST NOT replace
a recorded one. A commit MAY carry the deal's accepted `delivery_deadline_seconds`. A first commit
SHALL make its decision in a decision transaction, reading its pool's facts in that
transaction's session. A first commit whose accepted deadline exceeds the delivery deadline
its pool resolves MUST be refused as a conflict, leaving the reservation's state unchanged
and recording nothing; a pool that resolves none MUST refuse no commit on the deadline's
account. A repeated commit MUST NOT be judged against its pool's delivery deadline. A
commit MUST answer with the reservation as the authority recorded it,
through every client layer between the caller and the authority.

#### Scenario: A resume pass commits a lease again

- **WHEN** a storefront's resume pass commits a `leased` reservation with a window it
  computed from the current time
- **THEN** the reservation is returned unchanged, with the window its first commit recorded

#### Scenario: A truncated lease is committed again

- **WHEN** a lease committed until T2 is truncated to T1 and a commit then names T2
- **THEN** the reservation is returned unchanged and the lease ends at T1

#### Scenario: A first commit names more than was reserved

- **WHEN** a reservation reserved for 12:00 through 14:00 is first committed naming 12:00 through 15:00
- **THEN** the commit is refused as a conflict, and the reservation stays `reserved`

#### Scenario: A hold placed before the deal had an escrow is committed

- **WHEN** a reservation that records no escrow is committed with a deal reference naming
  one
- **THEN** the reservation records that escrow, and an operator finds it through the site's
  escrow filter

#### Scenario: A releasing lease is committed again

- **WHEN** a commit names a reservation whose release is in flight
- **THEN** it is refused, and the reservation stays `releasing` with its release handle

#### Scenario: The pool was shortened below the deal's accepted deadline

- **WHEN** a deal accepted with 1800 seconds is first committed after its pool's delivery
  deadline was lowered to 900
- **THEN** the commit is refused as a conflict, and the reservation stays `reserved` with
  no deadline recorded

### Requirement: Activation records its instant once and changes nothing else

Activation MUST be admissible only for a lease: a `leased` reservation with a lease end, at or after its lease start, or, for a lease recorded with a preparation start, at or after that start. Where `activated_at_utc` is null it MUST write it in one transaction; where set, it MUST return the reservation unchanged. From any other state, and on a `leased` reservation with no lease end, it MUST be refused with nothing written. It MUST NOT change state or window, record a capacity event, or alter admission. It MUST answer 200 with the recorded reservation, 404 for an unknown one, and 409 when refused, naming the state, or for a reservation with no lease end saying that it has no lease tail.

#### Scenario: A leased reservation is activated

- **WHEN** activation is requested for a `leased` reservation with no `activated_at_utc`
- **THEN** the site records the instant from its own clock and returns the reservation with it
- **AND** the lease's state, start and end are unchanged and no capacity event is recorded

#### Scenario: A prepared lease is activated during preparation

- **WHEN** activation is requested at 08:41 for a lease from 09:00 recorded with a preparation start of 08:30
- **THEN** the site records 08:41, and the lease still starts at 09:00

#### Scenario: Activation is retried

- **WHEN** activation is requested again for an activated lease, including after the site restarts
- **THEN** the site returns the reservation with the instant the first activation recorded

#### Scenario: A lease is truncated before activation

- **WHEN** a lease committed until T2 is truncated to T1 and then activated
- **THEN** the response carries the end T1 and the activation instant, and the lease still ends at T1

#### Scenario: A truncation falls between a lost acknowledgement and its retry

- **WHEN** activation succeeds without its answer reaching the caller, the lease is then truncated, and activation is retried
- **THEN** the retry returns the shorter end and the original activation instant, and neither call extends the lease

#### Scenario: Release already claimed the lease

- **WHEN** activation is requested for a reservation that is `releasing`, `release_failed`, `unmanaged`, `released` or `force_released`
- **THEN** the site answers 409 naming the state, writes nothing, and the release is not undone

#### Scenario: An uncommitted hold is activated

- **WHEN** activation is requested for a `reserved` reservation
- **THEN** the site answers 409 and the hold stays uncommitted and unactivated

#### Scenario: An open-ended hold is activated

- **WHEN** activation is requested for a `leased` reservation committed with no lease end
- **THEN** the site answers 409 saying it has no lease tail, and the reservation's `activated_at_utc` stays null

#### Scenario: An unknown reservation is activated

- **WHEN** activation names a reservation the site does not hold
- **THEN** the site answers 404 and writes nothing

#### Scenario: Admission around an activated lease

- **WHEN** a new reservation overlaps an activated lease's agreed window
- **THEN** admission accounts the activated lease against capacity exactly as before activation

### Requirement: Commit records an activation deadline on the site's own clock

The first commit of a reservation MUST record an activation deadline where the commit names a lease end and either carries the deal's accepted `delivery_deadline_seconds` or the reservation's pool resolves a delivery deadline: the later of the site's own instant of that commit and the lease start, plus the accepted value where the commit carries one, on every pool, else plus the value the pool resolves. A first commit of a reservation recorded with a preparation start MUST instead record its lease start as its activation deadline. The commit MUST NOT carry, and the site MUST NOT read, a commitment instant from the committer. A commit that carries none, to a pool that resolves none, MUST record none, and a commit naming no lease end MUST record none whatever it carries or its pool resolves. The pool read MUST be that of the bucket the reservation is bound to at the commit. Where the lease start is later than the commit, the site's deadline and the storefront's run from the same agreed instant read on two clocks, so the site's clock and the storefront's MUST be kept synchronised within the clock bound the operator handbook states; the site MUST apply no leeway of its own, and a delivery recorded within that bound of the storefront's deadline on such a lease is the seller's risk (`docs/guidance/engineering/adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers the difference"). A recorded deadline MUST NOT be rewritten by a repeated commit, by activation, by truncation, by a rebinding of the reservation, or by a later change to the pool. A reservation committed before the site recorded deadlines MUST carry none. The site's reservation view, and the reservation a commit answers with through every client layer, MUST show the deadline as `activation_deadline_utc`, null where none is recorded.

#### Scenario: A commit carries the deal's accepted deadline

- **WHEN** a reservation in a pool resolving 1800 seconds is first committed at 10:00 on the site's clock with an accepted deadline of 1800 seconds and a lease starting at 10:00
- **THEN** the site records an activation deadline of 10:30, and the commit's answer carries it

#### Scenario: A lease starts after the commit

- **WHEN** a lease starting at 12:00 is first committed at 10:00 on the site's clock with an accepted deadline of 1800 seconds
- **THEN** its activation deadline is 12:30, and its agreed window is unchanged

#### Scenario: A prepared lease is committed

- **WHEN** a reservation recorded with a preparation start of 08:30 is first committed for 09:00 through 13:00
- **THEN** its activation deadline is 09:00

#### Scenario: A late settlement commits a lease whose start has passed

- **WHEN** a lease that started at 09:00 is first committed at 10:00 on the site's clock with an accepted deadline of 1800 seconds
- **THEN** its activation deadline is 10:30, not 09:30

#### Scenario: A commit carries no accepted deadline

- **WHEN** a commit carrying no accepted deadline names a reservation in a pool resolving 1800 seconds
- **THEN** the site records a deadline from the pool's 1800 seconds

#### Scenario: A commit carries a deadline to a pool that resolves none

- **WHEN** a commit carrying an accepted deadline of 1200 seconds names a reservation in a pool that resolves none
- **THEN** the site records the deadline from 1200 seconds

#### Scenario: A commit carries no deadline to a pool that resolves none

- **WHEN** a commit carrying no accepted deadline names a reservation in a pool that resolves none
- **THEN** the reservation is committed with no activation deadline

#### Scenario: A quota commit names no lease end

- **WHEN** a commit naming no lease end names a reservation in a pool resolving 1800 seconds
- **THEN** the reservation is committed with no activation deadline

#### Scenario: The pool was lengthened after the deal was accepted

- **WHEN** a deal accepted with 1800 seconds is committed after its pool's deadline was raised to 3600
- **THEN** the site records the deadline from 1800 seconds

#### Scenario: A commit is repeated after the pool changes

- **WHEN** a committed reservation is committed again, naming another accepted deadline, after its pool's delivery deadline changed
- **THEN** it is returned unchanged with its recorded deadline, and is not judged again against the pool

#### Scenario: A lease predates the deadline

- **WHEN** the site's schema is migrated over a lease committed before it recorded deadlines
- **THEN** the lease carries no activation deadline

## ADDED Requirements

### Requirement: A reserve may admit a preparation window before the lease start

A reserve, and an accepted hold, MAY carry `preparation_start_utc`, before its lease start. The site MUST admit the reservation's capacity from that instant to its lease end, MUST store it on the reservation, and MUST count the reservation from it in every overlap computation and in the capacity it projects. The reserve's answer, the site's reservation view and the compute contract's `LeaseView` MUST show it. The site's signed projection MUST state that it supports preparation windows. A reserve without the field MUST behave as before.

#### Scenario: A scheduled deal reserves a preparation window

- **WHEN** a storefront reserves 09:00 through 13:00 with a preparation start of 08:30
- **THEN** capacity is admitted from 08:30, the answer echoes the preparation start, and a later reservation overlapping 08:30 through 09:00 on the same resource is not admitted against it

#### Scenario: A reserve without a preparation window

- **WHEN** a storefront reserves without `preparation_start_utc`
- **THEN** the site admits and records the lease window as it does today
