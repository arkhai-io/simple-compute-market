## ADDED Requirements

### Requirement: Commit records an activation deadline on the site's own clock

The first commit of a reservation MUST record an activation deadline where the commit names a lease end and either carries the deal's accepted `delivery_deadline_seconds` or the reservation's pool resolves a delivery deadline: the later of the site's own instant of that commit and the lease start, plus the accepted value where the commit carries one, on every pool, else plus the value the pool resolves. The commit MUST NOT carry, and the site MUST NOT read, a commitment instant from the committer. A commit that carries none, to a pool that resolves none, MUST record none, and a commit naming no lease end MUST record none whatever it carries or its pool resolves. The pool read MUST be that of the bucket the reservation is bound to at the commit. Where the lease start is later than the commit, the site's deadline and the storefront's run from the same agreed instant read on two clocks, so the site's clock and the storefront's MUST be kept synchronised within the clock bound the operator handbook states; the site MUST apply no leeway of its own, and a delivery recorded within that bound of the storefront's deadline on such a lease is the seller's risk (`docs/guidance/engineering/adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers the difference"). A recorded deadline MUST NOT be rewritten by a repeated commit, by activation, by truncation, by a rebinding of the reservation, or by a later change to the pool. A reservation committed before the site recorded deadlines MUST carry none. The site's reservation view, and the reservation a commit answers with through every client layer, MUST show the deadline as `activation_deadline_utc`, null where none is recorded.

#### Scenario: A commit carries the deal's accepted deadline

- **WHEN** a reservation in a pool resolving 1800 seconds is first committed at 10:00 on the site's clock with an accepted deadline of 1800 seconds and a lease starting at 10:00
- **THEN** the site records an activation deadline of 10:30, and the commit's answer carries it

#### Scenario: A lease starts after the commit

- **WHEN** a lease starting at 12:00 is first committed at 10:00 on the site's clock with an accepted deadline of 1800 seconds
- **THEN** its activation deadline is 12:30, and its agreed window is unchanged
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

### Requirement: An unactivated lease is due at its activation deadline

A lease with an activation deadline and no recorded activation MUST be due at or after the earlier of that deadline and its lease end, an instant equal to the reading counting as due. A lease with a recorded activation, and a lease with no activation deadline, MUST be due only at its lease end; a null `activated_at_utc` MUST NOT by itself make a lease due. Admission MUST account a lease's agreed window whatever its deadline, and its capacity MUST stay held until release succeeds.

#### Scenario: A storefront stops before delivery

- **WHEN** a lease's activation deadline passes with no activation recorded and its lease end still ahead
- **THEN** the lease is due

#### Scenario: A lease was activated before its deadline

- **WHEN** an activated lease's activation deadline passes with its lease end still ahead
- **THEN** the lease is not due

#### Scenario: A lease with no deadline was never activated

- **WHEN** a lease with no activation deadline and no recorded activation is read before its lease end
- **THEN** the lease is not due

#### Scenario: A reservation overlaps a lease past its deadline

- **WHEN** a new reservation overlaps the agreed window of a lease whose activation deadline has passed and whose release has not succeeded
- **THEN** admission still accounts the lease against capacity

## MODIFIED Requirements

### Requirement: The lease lifecycle's writes are conditional transitions

Each write the lease lifecycle makes to a reservation MUST be a transition conditioned on
the reservation's current state, refused, with nothing written, from any other state, so
that a lifecycle acting on a stale read cannot undo what an operator or a completed release
recorded:

- Entering `releasing` MUST be allowed from `reserved`, `leased`, and `release_failed` (a
  retry). A reservation already `releasing` under the same release handle MUST be returned
  unchanged; one releasing under another handle MUST be refused.
- Every transition the lease lifecycle makes out of `leased` for a lease it read as due —
  a direct release where nothing was dispatched, recording a release failure, and entering
  `releasing` — MUST also be conditioned on what the due read observed of the lease: its
  lease end, any deadline the site enforces on it, and whether an activation was recorded.
  The site authority port MUST carry those observed values to the ledger. Where any of them
  has changed, the transition MUST be refused, with nothing written, no event, no report
  and no provider call. A transition made without observed values, as the releasing pass
  makes, MUST be conditioned on the state alone.
- Recording a release failure MUST be allowed from `reserved`, `leased`, and `releasing`. A
  `releasing` reservation MUST still be releasing under the handle the failure was
  observed for. A failure that takes a reservation out of `leased` with an end context
  MUST first record, in the same transaction, the lease-end report that context names,
  under the transition key a release and entering `releasing` use, and then its own
  failure report, so a failure never stands as the only report of the end it follows.
- Handing a reservation to an operator (`unmanaged`) MUST be allowed only from `leased`.
- Only a forced release MAY free an `unmanaged` reservation.

No interface MAY set a reservation's state other than through these transitions, commit,
release, expiry, and forced release.

#### Scenario: A stale cycle meets a lease an operator took over

- **WHEN** a lease cycle that read a lease as `leased` asks to begin releasing it after an
  operator has taken it over
- **THEN** the transition is refused, and the reservation stays `unmanaged`

#### Scenario: A stale failure meets a force-released lease

- **WHEN** a release failure observed before an operator force-released the lease is
  recorded afterwards
- **THEN** it is refused, the reservation stays `force_released`, and its capacity stays free

#### Scenario: A caller asks to set a state directly

- **WHEN** a caller wants a reservation in a given state
- **THEN** no ledger operation writes a state it names; the reservation reaches the state
  only through the lifecycle's transitions

#### Scenario: Activation wins against a stale due read

- **WHEN** a cycle reads a lease due at its activation deadline, and the lease is activated
  before the cycle asks to begin releasing it
- **THEN** the transition is refused with nothing written, and the lease stays `leased`
  until its lease end

#### Scenario: Expiry wins against activation

- **WHEN** a cycle begins releasing a lease it read as due and unactivated, and activation
  is requested afterwards
- **THEN** the lease is `releasing` once, and the activation is refused

#### Scenario: Activation wins against a stale direct release

- **WHEN** a cycle reads an unactivated lease with nothing dispatched as due at its
  activation deadline, and the lease is activated before the direct release is recorded
- **THEN** the release is refused with nothing written and no report, and the lease stays
  `leased`

#### Scenario: A release fails directly at the activation deadline

- **WHEN** a cycle claims an unactivated lease at its activation deadline and records a
  release failure for it straight from `leased`
- **THEN** the site records the activation-lapse report and then the failure's report
  under cause `release_failed`, in one transaction, and the lease is `release_failed`

#### Scenario: A truncation falls between the due read and the claim

- **WHEN** a lease's end is truncated after a cycle read it as due and before the cycle asks
  to begin releasing it
- **THEN** the transition is refused with nothing written, and a later cycle reads the lease
  again

### Requirement: The site authority reads pool facts through an injected port

A site authority SHALL obtain every Resource Pool fact it decides on — whether the pool
exists, whether it is enabled, the offering modes it delivers, whether its
declarations need a host, and the delivery deadline it resolves — through a pool-facts
reader its composition root supplies, and SHALL NOT read the pool authority's
persistence or import the pool capability. The reader SHALL be required: no site
authority is constructed without one. Every read SHALL take the session of the
transaction making the decision, so a decision is judged against the pool state that
transaction sees.

The port's values SHALL be structural, so a reader satisfies it without importing the
site authority. A pool the reader does not find SHALL be reported as not existing, not
enabled, with unreadable deliverable modes, and as needing a host exactly when its
composition supplies a host requirement.

#### Scenario: Admission reads pool facts in its own transaction

- **WHEN** a claim is reserved against a declaration in a pool
- **THEN** the pool's enablement, deliverable modes, and host need are read through the
  composition's reader in the session that creates the reservation

#### Scenario: Registration names a pool the reader does not find

- **WHEN** a capacity registration names a pool the reader reports as not existing
- **THEN** the registration is refused and no declaration is written or changed

#### Scenario: The offered read meets a pool the reader does not find

- **GIVEN** a composition supplying a host requirement
- **WHEN** the offered read reaches a declaration whose pool the reader reports as not
  existing
- **THEN** the declaration is judged as one in a backed pool whose provider needs a
  host: it is offered enabled only when it has a usable host, as admission judges it

#### Scenario: The site authority is installed without the pool capability

- **WHEN** the site authority's package is inspected
- **THEN** it neither imports nor declares the pool authority or its contracts
  distribution

#### Scenario: Commit reads the pool's resolved delivery deadline in its own transaction

- **WHEN** a reservation is first committed
- **THEN** the delivery deadline its pool resolves is read through the composition's
  reader in the session that records the commit

### Requirement: Commit begins a lease once and never resurrects one

The first commit of a reservation MUST leave it `leased` with its window: the start named,
else the time of the commit, and the end named. A lease with no negotiated start therefore
begins at commit. A repeated commit of a `leased` reservation MUST return it unchanged and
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

### Requirement: Resource-pool projection metadata
The `site_resource_pools` projection MAY carry allowlisted, additive pool-level metadata alongside per-resource inventory: `label`, `enabled`, `mechanism` (the pool's configured provider kind, e.g. `"vm.ansible"` -- never provider credentials or connection configuration), opaque `policy_tags`, a generic `pool_views` map, and `delivery_deadline_seconds`, the delivery deadline the pool resolves, which the hosting service writes from the resolver its pool-facts reader uses and omits where the pool resolves none. A projection producer omitting pool metadata, or a pool absent from a supplied metadata source, MUST yield a resource-pool row with no `pool_metadata` key at all, not an empty one -- older producers and consumers observe no behavioral change. Any change to projected pool metadata MUST advance that projection's existing revision and digest identically to a resource-level change.

`pool_views` is domain-neutral at this layer: the site-capacity projection carries it as an opaque `dict[str, Any]` and MUST NOT interpret its contents or require any provider-specific key names. Domain-owned content lives under a versioned key inside it (mirroring the existing per-resource `publication_views` convention) -- for example, an Ansible-provider pool's configured VM size defaults are published as `pool_views["vm.ansible_pool_defaults.v1"]`, a mapping shaped and populated entirely by the VM provisioning domain, never by the generic site-capacity or resource-pool packages. A view keyed by a domain/mechanism name (for example `vm.*`) MUST only be published for a pool whose `mechanism` actually matches that domain -- a stale or orphaned provider-specific configuration row for a pool that no longer uses that provider MUST NOT surface that provider's view.

A resource-pool row's per-resource `attributes` are the capacity declaration's own declared attributes, except domain view configuration published as a view. An attribute the declaration does not declare MUST be omitted from `attributes`, not published as null.

Every per-resource member MUST carry a non-empty `resource_type`: the resource kind the site records for its declaration, which is the site's default kind when the declaration names none. A consumer judges whether a member can serve a claim by its kind, so a producer MUST NOT omit it or publish it as null, and a consumer MAY treat a member without one as malformed. The resource kind is the category a claim matches by equality; it does not state which dimensions the resource declares. Every VM declaration carries `compute.gpu`, whether or not it declares GPUs, and every VM claim names `compute.gpu`.

#### Scenario: Older producer omits pool metadata
- **WHEN** a resource-pool projection is produced with no pool-metadata source configured
- **THEN** every resource-pool row is emitted with the same shape as before pool metadata existed, with no `pool_metadata` key

#### Scenario: Pool metadata changes with unchanged resource inventory
- **WHEN** only a pool's `label`, `enabled` state, `policy_tags`, or `pool_views` content changes and its resource inventory does not
- **THEN** the resource-pool projection's revision and digest advance, identically to a resource-level change

#### Scenario: Provider credentials never enter the projection
- **WHEN** a pool's provider-specific configuration contains connection details or credentials alongside allowlisted fields
- **THEN** the projected `pool_metadata` and `pool_views` contain only the allowlisted fields; credentials and connection configuration are never present

#### Scenario: A stale provider-specific configuration row does not leak its view
- **WHEN** a pool's `mechanism` no longer matches the provider that a leftover provider-specific configuration row belongs to
- **THEN** that provider's versioned view is absent from `pool_views`, regardless of whether the stale row still exists

#### Scenario: An unset host-level attribute is omitted, not published as null
- **WHEN** a capacity declaration declares no GPU model
- **THEN** the corresponding resource-pool row's `attributes` carries no key for it, rather than a null value

#### Scenario: A declaration naming no resource kind is projected with the recorded one
- **WHEN** a capacity declaration is registered without naming a resource kind
- **THEN** its projected member carries the kind the site recorded for it, never an absent or null `resource_type`

#### Scenario: A VM declaration without GPUs keeps the VM kind
- **WHEN** a VM declaration states vCPU and memory and no GPU
- **THEN** it is projected as `compute.gpu`, and a VM claim for a shape stating no GPUs can be admitted against it

#### Scenario: A pool's resolved delivery deadline is projected

- **WHEN** a pool states no delivery deadline and its provider declares 1800 seconds
- **THEN** its projected `pool_metadata` carries `delivery_deadline_seconds` 1800, the value a commit to it is bounded by

#### Scenario: A pool resolving none projects no deadline

- **WHEN** a pool states `none`
- **THEN** its projected `pool_metadata` carries no `delivery_deadline_seconds` key
