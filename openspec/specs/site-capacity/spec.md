# Site Capacity Specification

## Purpose

Define authoritative site ledgers, storefront capacity projections, reservations, aggregation, and event delivery.

## Requirements

### Requirement: Site-authoritative capacity
A site authority MUST own physical resource capacity and allocations; a storefront MUST reach capacity only through the CapacityClient boundary and MUST treat its own view as a projection.

#### Scenario: Site authority is unavailable
- **WHEN** listing reconciliation cannot obtain an authoritative snapshot
- **THEN** it skips capacity-driven close/reopen actions rather than treating ignorance as zero capacity

### Requirement: Storefront capacity-claim identity

VM compute listings MUST normalize surrounding whitespace and carry at least one valid `pool_id` or `resource_id`. Every supplied identity MUST begin with an alphanumeric character, contain only letters, digits, `.`, `_`, `:`, or `-`, and contain at most 128 characters. Where a reservation claim is constructed, a listing carrying `resource_id`, whether alone or with `pool_id`, produces a resource-specific claim and excludes `pool_id`. Ordinary pool-scoped claims MUST NOT require or select a `vm_host` or `resource_id`. Which listings construct a claim at all is stated below; carrying a valid identity is an invariant of every listing, including one no claim is ever constructed for.

Claim construction MUST reject a missing, empty, or malformed settlement order and any extracted claim lacking both identities before probing or reserving capacity. Stored listings that violate the identity invariant MUST fail closed on publication or republication. Resuming such a listing MUST return an actionable conflict before changing pause state or contacting a registry; the seller-authenticated close operation MUST remain available without implicit identity backfill or automatic unpublication.

Where capacity admission is requested for such a listing, a pool-only listing produces a pool-scoped reservation claim and a listing carrying Physical Resource identity produces a resource-scoped claim. A listing with no admission authority behind it constructs no reservation claim at all, so this construction does not apply to it; its identity requirements are unchanged.

#### Scenario: Pool-only listing creates an ordinary reservation
- **WHEN** a buyer reserves through a listing carrying `pool_id` without `resource_id`
- **THEN** the claim carries `pool_id` and capacity/shape attributes without requiring or selecting a specific host or resource

#### Scenario: Resource-only listing creates a specific reservation
- **WHEN** a buyer reserves through a listing carrying `resource_id` without `pool_id`
- **THEN** the claim carries the explicit `resource_id` and does not require pool-scoped matching

#### Scenario: Listing carries both capacity identities
- **WHEN** a listing carries both `pool_id` and `resource_id`
- **THEN** the claim carries `resource_id` and drops `pool_id`

#### Scenario: Listing carries neither capacity identity
- **WHEN** a compute listing is created without `pool_id` or `resource_id`
- **THEN** model validation rejects it before persistence or publication

#### Scenario: Listing carries a malformed capacity identity
- **WHEN** a supplied identity is empty, whitespace-only, malformed, or too long
- **THEN** model validation rejects it before persistence or publication

#### Scenario: Settlement order is absent or malformed
- **WHEN** VM fulfillment receives no valid non-empty settlement order
- **THEN** fulfillment fails before probing or reserving capacity rather than constructing an unscoped claim

#### Scenario: Legacy-invalid listing is resumed
- **WHEN** an operator resumes a stored listing that lacks a valid capacity identity
- **THEN** the storefront returns an actionable conflict without changing pause state or contacting a registry

#### Scenario: Legacy-invalid listing is explicitly closed
- **WHEN** the operator invokes the seller-authenticated close operation after the validation conflict
- **THEN** the storefront removes it from active registry discovery without inventing a capacity identity

#### Scenario: A listing with no admission authority is not reserved against

- **WHEN** capacity admission is attempted for a listing with no admission authority behind it
- **THEN** no reservation claim is constructed and the attempt is refused

### Requirement: Offering mode is enforced through fulfillment

The same pool-declaration membership predicate MUST be applied independently when the site authority admits a reservation, when fulfillment schedules a Settlement Resource, and immediately before provider dispatch. Scheduling and provisioning MUST re-read the selected Resource Pool's current declaration, including on an idempotent retry or a previously prepared provider operation. Withdrawing a mode after a hold or assignment therefore blocks new execution in that mode without mutating the historical requested mode.

Pool mode authorization and cross-mode physical accounting are independent checks. Declaring both `vm` and `bare_metal` authorizes both delivery paths but does not permit an exclusive whole-host allocation to overlap a live shareable slice; conversely, conflict-free capacity does not authorize an undeclared mode.

#### Scenario: Mode is withdrawn after reservation

- **WHEN** a Resource Pool removes the reservation's mode before scheduling
- **THEN** scheduling refuses the reservation without selecting another pool, mode, site, or executor

#### Scenario: Mode is withdrawn after provider input is prepared

- **WHEN** a Resource Pool removes the assignment's mode before a prepared create operation is dispatched
- **THEN** fulfillment refuses before provider I/O and does not treat the snapshot as permanent permission

#### Scenario: Pool declares both physical modes

- **WHEN** a Resource Pool declares `vm` and `bare_metal` but a shareable VM slice already holds the Physical Resource
- **THEN** an exclusive bare-metal request is still refused by cross-mode physical accounting

### Requirement: Admission applies the pool provider's host requirement

Where its composition supplies a host requirement for fulfillment providers, a
site authority SHALL treat a capacity declaration as an ineligible admission
candidate when the provider of the declaration's pool needs a host and the
declaration has no usable host. A declaration has a usable host only when it
names a host its composition reports as taking new delivery: a host that is
registered and enabled. A provider identity absent from a supplied requirement
SHALL be treated as needing a host. A composition that supplies no requirement
SHALL NOT apply one. A composition that supplies a requirement but no report of
the hosts taking new delivery SHALL treat every named host as usable.

Probe, reserve, resize, and the reassignment of a reservation to another
settlement resource SHALL apply the same eligibility, each reading the hosts
taking new delivery in its own transaction. The site authority SHALL learn of
hosts only the identifiers of those taking new delivery, as its composition
supplies them, and SHALL NOT read host connection information.

An ineligible candidate is refused in the ordinary capacity-refusal way: it does
not match, and a claim that no other candidate satisfies receives the same no-
capacity answer as any other unservable claim. A reassignment to an ineligible
settlement resource is refused as a capacity conflict.

#### Scenario: A host-requiring pool holds a declaration naming no host

- **GIVEN** a composition supplying a host requirement in which the pool's
  provider needs a host
- **AND** a matching capacity declaration in that pool names no host
- **WHEN** a claim is probed or reserved
- **THEN** that declaration does not match and no hold is created against it

#### Scenario: A declaration names a disabled host

- **GIVEN** a composition supplying a host requirement in which the pool's
  provider needs a host
- **AND** a matching capacity declaration in that pool names a registered host
  that is disabled
- **WHEN** a claim is probed, reserved, or resized onto it
- **THEN** that declaration does not match, and a claim no other declaration
  satisfies receives the ordinary no-capacity answer

#### Scenario: A disabled host is enabled again

- **GIVEN** a declaration that did not match because its host was disabled
- **WHEN** the host is enabled and a matching claim is reserved
- **THEN** the declaration matches as any other eligible declaration does

#### Scenario: A declaration names a host with no registration

- **GIVEN** a composition supplying a host requirement in which the pool's
  provider needs a host
- **AND** a matching capacity declaration in that pool names a host that has no
  registered host record
- **WHEN** a claim is probed or reserved
- **THEN** that declaration does not match and no hold is created against it

#### Scenario: A reservation is reassigned to a declaration with no usable host

- **WHEN** scheduling reassigns a held reservation to a settlement resource whose
  declaration names a disabled host, in a pool whose provider needs a host
- **THEN** the reassignment is refused as a capacity conflict and the
  reservation's debit is unchanged

#### Scenario: The pool's provider is absent from the supplied requirement

- **GIVEN** a composition supplying a host requirement that does not name the
  pool's provider
- **WHEN** a claim matches a declaration in that pool that names no host
- **THEN** the declaration does not match

#### Scenario: A composition supplies no host requirement

- **GIVEN** a composition that supplies no host requirement
- **WHEN** a claim matches a capacity declaration that names no host
- **THEN** it is admitted as any other matching declaration is

#### Scenario: A composition supplies no report of hosts taking new delivery

- **GIVEN** a composition that supplies a host requirement but no report of the
  hosts taking new delivery
- **WHEN** a claim matches a declaration naming a host, in a pool whose provider
  needs one
- **THEN** it is admitted as any other matching declaration is

### Requirement: Reservation scheduling view
A capacity reservation MUST expose its identity, lifecycle state, hold expiry, reserved dimensions, resource kind, and generic scheduling constraints through the site-authority boundary. Scheduling MUST reject a missing or expired reservation and any request that conflicts with the reservation's generic physical requirements. Commercial agreement identity and terms remain at the storefront and MUST NOT be required by generic scheduling.

#### Scenario: Reservation is missing
- **WHEN** scheduling references a `capacity_reservation_id` that the site authority does not know
- **THEN** scheduling reports a missing-reservation error before policy selection

#### Scenario: Reservation hold expired
- **WHEN** scheduling references an uncommitted hold whose expiry has passed
- **THEN** scheduling reports reservation expiry before policy selection

#### Scenario: Request exceeds reserved dimensions
- **WHEN** a scheduling request asks for more of a dimension than the reservation holds
- **THEN** scheduling reports a request mismatch before assignment or provider execution

### Requirement: Reservation lifecycle
Capacity reservation MUST use a hold/commit/release lifecycle keyed by durable allocation identity, support expiry of uncommitted holds, and be idempotent for retries.

`reserve()` is idempotent by its required `placement_key` (see "Reserve replay is keyed by the deal's placement"), not by `deal_ref`'s `escrow_uid`: a caller retrying `reserve()` after a crash — before it durably recorded the first reservation's identity elsewhere — repeats the placement key and does not double-reserve capacity. `escrow_uid` remains bookkeeping recorded on the reservation, and a reserve whose escrow is held by another placement is refused.

#### Scenario: Two buyers reserve the same final unit
- **WHEN** concurrent requests race at one site
- **THEN** the authoritative ledger commits at most one reservation

#### Scenario: Reserve is retried for the same deal before its identity is durably recorded elsewhere
- **WHEN** `reserve()` is called again with the same `placement_key` while the first reservation is still in a held state
- **THEN** the existing reservation is returned and no additional capacity is admitted

#### Scenario: Reserve is retried after the prior hold expired
- **WHEN** `reserve()` is called again with the `placement_key` of a reservation that has since expired or been released
- **THEN** that reservation is returned in its current state and no new capacity is admitted; a new attempt names a new placement key and is admitted as if no prior attempt had occurred

### Requirement: Multi-site aggregation
A storefront MAY aggregate multiple site clients as soft state but MUST route each reserve to one authority and MUST NOT create cross-site hard-state capacity of its own.

#### Scenario: One site cannot satisfy a request
- **WHEN** another configured site can satisfy it
- **THEN** the aggregator may reserve at the eligible site and records which site owns the allocation

### Requirement: Capacity and deal events
Site authorities MUST publish anonymous versioned capacity deltas for projection subscribers and MUST route deal-scoped execution events to the owning storefront. Capacity deltas for multidimensional resources MUST report the per-dimension availability change so consumers do not infer one dimension from another.

#### Scenario: Capacity is released
- **WHEN** an allocation release commits in the site ledger
- **THEN** subscribers can observe a capacity version advance and reconcile listings idempotently

### Requirement: Cross-mode physical accounting
Shareable VM slices and exclusive bare-metal allocations referring to the same physical host MUST conflict according to allocation mode before executor work starts.

A capacity declaration carries the fields this accounting reads — `physical_host_id` and `allocation_mode` — at the top level of its attributes and nowhere else. A domain's publication settings MUST NOT repeat them, so the value the site authority accounts with is the only value there is.

#### Scenario: VM slice is held
- **WHEN** an exclusive bare-metal reservation targets the same physical host
- **THEN** the site ledger rejects the exclusive reservation

#### Scenario: A bare-metal declaration is registered
- **WHEN** a bare-metal declaration names its physical machine and allocation mode
- **THEN** both are top-level attributes, and its publication settings carry neither

### Requirement: Multidimensional capacity accounting
A site resource MAY declare total capacity across more than one named quantity dimension (for example `gpu_count`, `vcpu_count`, `ram_gb`, `disk_gb`); a claim's requested quantities MUST be checked and held against every declared dimension, not only a single default quantity, with held/available accounting kept exact under concurrent holds. A dimension a resource does not declare MUST NOT be assumed to have room. This accounting is per resource row: it does not aggregate or cross-check declared or held capacity across multiple resource rows that happen to share a physical host (see "Cross-mode physical accounting" above for the one cross-row check that does exist, which is scoped to exclusive/shareable mode conflicts, not capacity sums).

#### Scenario: A reservation would exceed a secondary dimension
- **WHEN** a claim requests more of a declared dimension (for example memory) than the resource has available, even though another dimension (for example GPU count) would fit
- **THEN** the reservation is rejected rather than admitted for a shape the resource cannot serve

#### Scenario: Concurrent holds accumulate per dimension
- **WHEN** two separate holds are placed on one shareable resource
- **THEN** each declared dimension's available quantity reflects the sum of both holds, not just the dimension the first hold happened to request

#### Scenario: Legacy single-quantity claims are unaffected
- **WHEN** a claim requests a quantity using a legacy single-quantity key (`units`, or a composition's alias such as the VM domain's `gpu_count`) instead of a dimensions map
- **THEN** it is checked and held exactly as it was before multidimensional capacity existed, translated internally to the composition's mirror dimension

### Requirement: Executor-neutral site authority
The site authority MUST own Physical Resources, settlement-relevant Resource Pool identities, Capacity Reservations, committed allocations, deal ownership references, capacity versions, and capacity events without depending on lease watchdogs, job runners, or concrete executor teardown states. A provisioner MAY stage administrative pool membership and provider configuration, but those records MUST NOT alter settlement selection until integrated through the site-authority boundary.

#### Scenario: Allocation is committed
- **WHEN** a valid Capacity Reservation is committed for executor work
- **THEN** the site authority records its allocation identity, physical accounting mode, offering mode, and deal ownership while leaving execution policy to the compute lifecycle

#### Scenario: Generic site package is installed alone
- **WHEN** site authority modules are imported without VM or bare-metal provisioning packages
- **THEN** resource, reservation, allocation, and event behavior remains available without concrete executor imports

### Requirement: Idempotent release recording
The site authority MUST record release exactly once for an allocation and advance capacity version only when the authoritative allocation transition commits. A release MUST name the `capacity_reservation_id` it releases; a release naming only an escrow MUST be refused as malformed with nothing released.

#### Scenario: Release command is repeated
- **WHEN** the compute lifecycle repeats a successful release command with the same allocation identity
- **THEN** the site authority returns the released state without duplicating capacity or event transitions

#### Scenario: A release names only an escrow
- **WHEN** a release request carries an escrow and no reservation identity
- **THEN** the site refuses it and releases nothing

### Requirement: Separate capacity and deal event semantics
Capacity projection events MUST remain anonymous and versioned, while deal-scoped lifecycle events MUST retain the owning deal/storefront reference recorded on the allocation.

#### Scenario: Allocation changes capacity and deal state
- **WHEN** an executor lifecycle transition releases an allocation
- **THEN** projection subscribers can reconcile from the capacity version and the owning storefront can correlate its deal event without either channel exposing the other's private payload

**Evidence**

- Explicit request identity, absence and undeclared-mode refusal, legacy reservation behavior, declaration narrowing, and independent cross-mode accounting: `kit/site/tests/integration/test_ledger.py`.
- Scheduling-time mode enforcement and withdrawal after reservation: `kit/fulfillment/tests/integration/test_scheduler.py`.
- Pre-dispatch enforcement, including a previously prepared operation after declaration withdrawal: `kit/fulfillment/tests/unit/test_fulfillment.py`.
- Deployed reservation-boundary refusal before a hold exists: `e2e-tests/tests/e2e/roles/scenarios/vms/test_pool_declared_offering_modes.py`.
- Site-tagged soft-state aggregation and failure isolation: `core/storefront/tests/unit/test_aggregation.py`.
- Storefront-to-site HTTP contract: `kit/site-client/tests/unit/test_client.py`, `kit/site-client/tests/unit/test_opacity.py`.
- “Do not close on ignorance” reconciliation: `domains/vms/storefront/tests/integration/test_publication_loop.py::test_a_listing_held_through_a_site_outage_stays_open_at_the_registry`.
- Shared feasibility predicate: `kit/site/tests/unit/test_resource_satisfies_requirement.py`.
- A stored declaration with no pool excluded from admission, both projections, scheduling, settlement assignment, and pool moves, logged, and still listed for its operator: `kit/site/tests/integration/test_ledger.py`; from projection and the injected exact matcher: `kit/site/tests/unit/test_projections.py` and `kit/site/tests/unit/test_dict_resource_satisfies_claim.py`; from the provisioning resource-pool projection: `provisioning/compute/service/tests/unit/services/test_capacity_inventory.py`.
- Session-scoped settlement assignment, locked reservation reads, and in-session backing-resource lookup: `kit/site/tests/integration/test_settlement_assignment.py`.
- Reservation supersede (`resize_reservation`) and unconditional settlement-abandonment hook invocation across TTL lapse, release, and resize: `kit/site/tests/integration/test_ledger.py`.
- One release-handle name: the ledger payload and model in `kit/site/tests/integration/test_ledger.py`; the published and updatable VM lease handle in `provisioning/compute/service/tests/integration/test_leases_api.py`, the published bare-metal lease handle in `provisioning/compute/service/tests/integration/test_bare_metal_leases_api.py`; and the deployed VM release path through teardown in `e2e-tests/tests/e2e/roles/scenarios/vms/test_full_deal.py`.
- Listing identity normalization and validation: `domains/vms/storefront/tests/unit/test_listing_model_capacity_identity.py`.
- Claim identity precedence and fail-closed construction: `domains/vms/storefront/tests/integration/test_vm_delivery_path.py`, `domains/vms/storefront/tests/unit/test_vm_fulfillment_planner.py`, and `domains/compute/delivery/tests/integration/test_drive_entry.py`.
- Listing publication and legacy-invalid remediation: `domains/vms/storefront/tests/integration/test_listings_api.py`.
- Per-site/family projection load-state reporting, including partial multi-site failure isolation, never-loaded retry, and `fetched_at` tracking: `core/storefront/tests/unit/test_site_projections.py`, `kit/capacity-publication/tests/unit/test_site_projection_state.py`, and `domains/vms/storefront/tests/unit/services/test_system_service.py`. A genuinely-loaded-empty site is distinguished from a never-loaded one, at both the producer and consumer level, rather than the empty case silently falling back to a different source: `domains/vms/storefront/tests/unit/test_remote_capacity_client.py`. A projected resource's own `available` field is used even when a separately-sourced fallback value is present: `domains/vms/storefront/tests/unit/test_reconciler.py`.
- Resource-pool projection metadata: allowlisting/redaction, deep-copy isolation, digest advancement, and old-shape preservation: `kit/site/tests/unit/test_projections.py` and `kit/site/tests/integration/test_capacity_projections.py`. Composition (`ResourcePool`/`AnsiblePoolConfig` -> allowlisted metadata): `provisioning/compute/service/tests/unit/services/test_capacity_inventory.py`; the provider/mechanism gate on a pool's views: `provisioning/compute/service/tests/unit/services/test_vm_inventory_views.py`. VM size defaults reachable through the real pool admin API end to end (`ProvisioningClient.create_pool` -> `AnsiblePoolConfigHandler` -> DB -> read-back): `provisioning/compute/service/tests/integration/test_pools_api.py`. The same defaults surfacing through the real projection consumer (`SiteCapacityClient.resource_pool_projection()` over the real in-process app): `provisioning/compute/service/tests/integration/test_capacity_api.py`. The chain's schema holding every mapped column, and an idempotent rerun: `provisioning/compute/service/tests/integration/test_migration_chain.py` and `test_database.py`. A declaration's GPU model reaching the projected resource's `attributes`, omitted rather than null when the declaration does not declare one, including when only the host record holds one: `provisioning/compute/service/tests/unit/services/test_capacity_inventory.py` and `provisioning/compute/service/tests/integration/test_capacity_api.py`.
- The real HTTP contract (`HealthResponse` server model through the actual `/api/v1/system/status` route to the real `StorefrontClient`) surfacing this state intact: `domains/vms/storefront/tests/integration/test_admin_api.py`.

Job-kind dispatch and deal-event routing across multiple storefront domains are not established by this capacity baseline.

**Capacity settlement lifecycle**

A **Capacity Reservation** records accepted capacity, the agreement/deal relationship, requested shape or units, lifecycle state, and any hold expiry. A reservation is not itself a concrete provisioning decision.

A **Capacity Settlement Assignment** is the idempotent scheduling decision that maps one unchanged Capacity Reservation to one concrete pooled Settlement Resource. Retrying assignment for the same unchanged reservation returns the existing decision rather than rerunning scheduling policy. An assignment alone does not imply that physical settlement succeeded or that a workload is active.

<a id="relationship-to-fulfillment-scheduling"></a>

**Relationship to fulfillment scheduling**

The site authority admits and persists capacity reservations. The higher-layer [fulfillment capability](../fulfillment/spec.md) binds an admitted reservation to a Settlement Resource and records that assignment through the site boundary before provider dispatch.

A reservation is scoped to the one provisioning authority (database) that admitted it; scheduling does not fall back to another site after admission. Cross-site ranking and any durable record of which site owns what is storefront aggregation policy applied before reservation — not a field this database carries, since one provisioning-service deployment is one site and every row in it already implicitly belongs to that site. Type-only imports from the site authority into fulfillment are prohibited because they would invert the kit dependency hierarchy.

`market_site` exports `resource_satisfies_requirement(resource_kind, available, attributes, required_resource_kind, required_dimensions, required_attributes) -> bool`, the one feasibility check both reservation-time admission and fulfillment's scheduling-time eligibility evaluate against. `required_resource_kind=None` accepts any resource kind, matching reservation admission's claim, where a resource-kind constraint is optional; scheduling always supplies a concrete one.

`CapacityLedgerService` exposes session-accepting entry points (`lock_reservation`, `assign_settlement_resource_in_session`, `backing_resource_id_in_session`, `iter_scheduling_candidates_in_session`) alongside its self-managed-transaction public methods (`get_reservation`, `assign_settlement_resource`, `get_reservation_backing_resource_id`, `reservation_payload_in_session`), so a higher-layer caller composing one transaction across reservation state and another authority's write — for example, fulfillment scheduling's settlement assignment — can open one session, drive both, and commit once. `market_site` remains unaware of what that other write is; the composition happens at the caller, which is why these are the only surface fulfillment scheduling needs from this package to keep the rebind and the settlement assignment atomic.

### Requirement: Site identity ownership boundary
Provisioning-owned site-capacity persistence MUST NOT redundantly store storefront-owned `site_id` on pools, resources, or reservations. The storefront aggregation boundary assigns the trusted site identity associated with a configured provisioning connection. A remote counterparty MUST NOT self-assert that identity in capacity payloads.

#### Scenario: Capacity payload attempts to assert site identity
- **WHEN** a provisioning endpoint returns or accepts a payload containing a caller-selected `site_id`
- **THEN** the storefront ignores that assertion and uses the identity bound to the configured connection
- **AND** provisioning capacity rows remain scoped by the local database authority rather than a redundant site column

**Internal capacity accounting**

A storefront-facing capacity reservation identifies the durable hold by `capacity_reservation_id` and exposes lifecycle metadata, expiry, and reserved dimensions. It does not expose the provisioning authority's initial accounting choice.

Within the site authority, a `CapacityBucket` is the per-declaration multidimensional accounting boundary: one bucket per capacity declaration, keyed by `backing_resource_id`, the declaration's resource id. `host_id` names the host its capacity is delivered through when it has one; a declaration delivered through no host has none. `CapacityReservationDebit` records the reservation's current bucket and debited dimensions. Scheduling may atomically replace that debit when it rebinds a reservation to another eligible resource and then records `settlement_resource_id`.

**Storefront projection families**

The site authority publishes two independent pull projections:

- `site_resource_pools` preserves resource-pool membership and the allowlisted per-resource inventory facts needed for individual-resource listings.
- `site_capacity_buckets` vertically groups resources with identical canonical grouping criteria and currently available dimensions. Each group exposes a deterministic digest-derived `capacity_group_key` and `resource_count`, but no internal capacity-bucket identifiers or duplicated physical-resource identifier list.

Each projection family has its own monotonic revision and canonical snapshot digest. Storefront caches replace complete generations atomically and retain the last complete generation when a refresh fails; unavailable projection state is distinct from an authoritative empty projection.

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

### Requirement: Projection rows name their pool `pool_id`

Every pool entry of the resource-pool projection and every bucket row of the
capacity-bucket projection MUST name its Resource Pool in a `pool_id` field, the name the
pool's identifier carries on every other surface.

Within the resource-pool projection, a resource's pool is the pool entry that contains it.
A publication view that repeats the pool's identifier MUST name that same pool, and a
consumer MUST treat a generation where it does not as invalid, holding what it derives
from that site rather than closing it.

#### Scenario: A site produces its projections

- **WHEN** a site produces either projection
- **THEN** each pool entry or bucket row names its pool in `pool_id`

#### Scenario: A publication view names a different pool than its container

- **WHEN** a resource's publication view names a pool other than the pool entry that
  contains the resource
- **THEN** the consumer treats the generation as invalid and holds that site's listings

### Requirement: Per-site projection load-state visibility
A storefront MUST report, per configured site and per independent projection family (resource-pool, capacity-bucket), whether that projection has never loaded, is currently loaded, is stale, or is unavailable. This state MUST be visible on the storefront's operator status surface, scoped per site and family — one site's load failure MUST NOT present as broad storefront degradation while other configured sites are healthy. A storefront MUST NOT persist projection generations durably across restart; retry-until-success plus this observable status is the accepted mechanism for a site being unreachable at storefront startup. Any future reader of these caches MUST treat a never-loaded or unavailable state as unknown, not as authoritative zero capacity — the same principle "Site authority is unavailable" already states for the legacy reconciliation path applies equally here.

#### Scenario: A configured site is unreachable at storefront startup
- **WHEN** the storefront starts and one configured site's projection load has not yet succeeded
- **THEN** operator status reports that site/family as not-yet-loaded rather than presenting an empty projection as authoritative, and the storefront continues retrying without blocking readiness for other configured sites

#### Scenario: One projection family fails to refresh after a successful load
- **WHEN** a resource-pool refresh fails while the capacity-bucket family advances
- **THEN** the storefront retains the previous resource-pool generation in memory as stale, reports that state on the status surface, and commits the capacity-bucket replacement independently

#### Scenario: A site's projection has genuinely loaded with zero pools
- **WHEN** a site's resource-pool projection has successfully loaded and that site currently has no pools
- **THEN** a projection consumer treats that site as an authoritative empty answer, distinct from a site whose projection has never loaded — it MUST NOT fall back to a different capacity source for that site on the theory that an empty result might mean the projection is unavailable

#### Scenario: A projected resource's own availability is authoritative
- **WHEN** a projected resource carries its own `available` field alongside a separately-sourced fallback availability value for the same resource
- **THEN** a consumer uses the projection's own `available` field regardless of whether the fallback value is present or absent — the projection's own live data is never conditionally discarded in favor of a fallback source

### Requirement: Capacity accounting is private to the site authority
The site authority SHALL account reservable capacity with `CapacityBucket` rows and SHALL store each active reservation's current backing in `CapacityReservationDebit`. A storefront-facing capacity reservation SHALL NOT expose a bucket identifier or backing physical-resource identifier. This extends to domain-specific physical-placement fields carried on the reservation (for example the `host_id` a reservation's execution reference carries), not only the site authority's own generic accounting identifiers -- any field that identifies which concrete physical resource is serving a reservation is a backing physical-resource identifier for the purposes of this requirement, regardless of which domain named it. Scheduling MAY atomically replace the current debit when it selects a different eligible bucket.

#### Scenario: Storefront reads a capacity reservation
- **WHEN** a storefront reads an admitted reservation
- **THEN** it receives lifecycle state and reserved dimensions without private bucket or backing-resource identity

### Requirement: Physical inventory and grouped capacity are separate projections
A site authority SHALL expose `site_resource_pools` from authoritative domain inventory and `site_capacity_buckets` from current bucket availability. Each projection SHALL have an independent monotonic revision and canonical digest. Grouped capacity SHALL contain deterministic grouping criteria and `resource_count`, SHALL NOT contain physical-resource identifiers, and SHALL NOT be used as an allocation target.

#### Scenario: Storefront refreshes grouped capacity
- **WHEN** the capacity-bucket projection revision changes
- **THEN** the storefront can replace that projection independently without receiving physical-resource identifiers or using a group as an allocation target

### Requirement: Committed dimensions remain authoritative through scheduling

Scheduling MUST NOT admit a dimension shape exceeding what the capacity reservation declares. Within that bound, a scheduling request MAY be narrower than the reservation — reflecting, for example, a negotiated shape change not yet expressed as a reservation resize, or a placement/pricing check against a candidate shape. The dimensions actually scheduled — not the reservation's own dimensions unconditionally — are the authoritative admitted resource shape carried with the selected settlement resource, so the domain fulfillment provider can interpret them without the caller retransmitting an independently computed shape. A negotiated shape change that is meant to persist resizes the reservation itself (supersede, never mutate) rather than relying on an implicit narrower scheduling request to represent it.

#### Scenario: Scheduling request narrower than the reservation is permitted
- **WHEN** a scheduling request asks for less of a dimension than the reservation holds
- **THEN** scheduling admits the narrower shape and records the dimensions actually scheduled, not the reservation's full dimensions, on the selected settlement resource

#### Scenario: Scheduling request exceeding the reservation is rejected
- **WHEN** a scheduling request asks for more of a governed dimension than the reservation holds
- **THEN** scheduling rejects the request before assignment or provider execution

### Requirement: A capacity declaration names the host it is delivered through

A capacity declaration delivered through a host MUST name that host as a `host_id`
field of the declaration, not as one of its attributes, and at most one
declaration MAY name a given host. A declaration delivered through no host names
none; naming a host is not required for a declaration to be valid, stored, or
projected. A registration naming a host another declaration names MUST be refused.
Execution references and a reservation's claim facts MUST take the host from that
field.

#### Scenario: A second declaration names a held host

- **WHEN** a declaration is registered with a `host_id` another declaration names
- **THEN** the registration is refused as a conflict and neither declaration changes

#### Scenario: A reservation is bound to a host

- **WHEN** a reservation is admitted against a declaration that names a host
- **THEN** its execution reference carries that declaration's `host_id`

#### Scenario: A declaration names no host

- **WHEN** a declaration is registered with no `host_id`
- **THEN** it is stored as declared and no host is inferred for it

### Requirement: Operator-administered capacity declarations

A site authority MUST accept operator-administered capacity resources as the
authoritative declaration of sellable capacity for one Physical Resource identity,
across every capacity dimension the declaration carries. A declaration is
authoritative for shape and quantity — what is declared sellable and how much of
it there is. Whether that declaration may be admitted against is a separate
property resolved outside the declaration, and a capacity resource MUST remain a
complete and authoritative declaration of its own shape regardless of that
property. A capacity declaration MUST be able to
express more than one dimension, and the authority MUST NOT require any particular
dimension to be present. Where an operator has declared capacity for a Physical
Resource, no other inventory record SHALL supply or override that resource's
projected capacity.

Every declaration MUST name its Resource Pool. A registration request that omits the
pool MUST be rejected at request validation rather than recorded against a default,
because registration replaces the whole declaration and a silently defaulted pool is
a reassignment nobody requested. A declaration naming a pool the site does not have
MUST be refused, whether it arrives as a registration or a document entry. A stored
declaration with no recorded pool MUST NOT be read as belonging to any pool.

#### Scenario: Shape authority is not admission authority

- **WHEN** a consumer reads a declared capacity resource
- **THEN** the declared shape and quantity are authoritative
- **AND** whether the declaration may be admitted against is resolved outside the declaration itself

#### Scenario: Operator declares multidimensional capacity

- **WHEN** an operator registers a capacity resource declaring several dimensions for
  a Physical Resource
- **THEN** the site authority records every declared dimension and admission,
  matching, and projection all read the declared values

#### Scenario: Declared capacity supersedes any other inventory record

- **WHEN** a Physical Resource has both an operator-declared capacity resource and an
  inventory record elsewhere describing the same resource
- **THEN** the declared capacity resource is authoritative and the other record does
  not contribute capacity

#### Scenario: Registration names a pool that does not exist

- **WHEN** a capacity registration names a Resource Pool the site does not have
- **THEN** it is refused as invalid and no declaration is written or changed

#### Scenario: Registration omits the pool

- **WHEN** a capacity registration request carries no pool identifier
- **THEN** it is rejected at request validation and no declaration is written or changed

#### Scenario: Declaration omits a dimension

- **WHEN** a capacity declaration carries only some dimensions
- **THEN** the authority accepts it and treats the omitted dimensions as undeclared
  rather than rejecting the declaration or substituting a value from another record

#### Scenario: A stored declaration has no pool

- **WHEN** a stored declaration carries no pool identifier
- **THEN** it is not projected, admitted against, or moved as a member of any pool, including one named `default`

### Requirement: Projected inventory is internally consistent

Projected physical inventory MUST NOT report attribute values that contradict the
same resource's projected capacity. A projected resource's capacity and its
descriptive attributes MUST derive from one authoritative record for that resource:
its capacity declaration, with every declared attribute projected except domain view
configuration already published as a view. No host inventory record contributes to
a projected resource's capacity or attributes. A projected resource's `enabled`
state MAY reflect whether the host its declaration names takes new delivery, as
"The resource-pool projection is built from capacity declarations and offers only
a usable host" states. A quantity MUST appear only in the projected capacity, never
duplicated as an attribute.

#### Scenario: Declared capacity disagrees with a legacy inventory value

- **WHEN** an operator-declared capacity resource reports a different quantity for a
  dimension than a legacy inventory record holds for the same resource
- **THEN** the projection reports the declared value in capacity, reports no
  attribute carrying the same quantity, and never reports the two disagreeing in one
  projected row

#### Scenario: Categorical hardware identity is projected

- **WHEN** a capacity declaration carries a categorical hardware attribute matched by
  equality rather than by sufficiency
- **THEN** the projection reports it as an attribute rather than as a capacity
  dimension, sourced from the same authoritative record as the capacity

### Requirement: A capacity declaration names no mandatory dimension

A capacity authority MUST accept a declaration expressing any non-empty set of
dimensions, MUST refuse a declaration expressing none, and MUST NOT write a
dimension the caller did not declare. Where a legacy scalar unit mirror is
maintained, the dimension it mirrors MUST be supplied by the composition root, the
way domain-specific claim aliases already are, rather than fixed in the shared
capacity module.

Where a caller declares capacity explicitly, the authority MUST NOT add a mirror
dimension to that declaration. The legacy scalar unit total MUST be optional, and
MUST be absent where the declaration names no mirror dimension — the existing
consistency check between the scalar and its mirrored dimension compares them when
both are present, so absence rather than a substituted zero is what keeps that check
meaningful. A declaration naming only dimensions a domain owns —
for example a credit balance with no compute dimension — MUST be stored as declared.

#### Scenario: A declaration names no compute dimension

- **WHEN** an operator declares capacity consisting only of a domain's own unit dimension
- **THEN** the stored declaration contains exactly that dimension
- **AND** no GPU or other compute dimension is manufactured

#### Scenario: A declaration names no dimension

- **WHEN** a declaration names no dimension: its `capacity` map is empty or absent,
  and no legacy scalar total stands in for it
- **THEN** the declaration is refused, and no declaration is written or changed

#### Scenario: A declaration has no mirror dimension to total

- **WHEN** a declaration names no dimension the legacy scalar mirrors
- **THEN** the scalar unit total is absent rather than zero
- **AND** the consistency check between the scalar and its mirrored dimension does not apply

#### Scenario: A legacy single-quantity claim is translated

- **WHEN** a claim requests a unit count through a legacy single-quantity key rather
  than a dimensions map
- **THEN** it is translated to the composition's mirror dimension, and the matching,
  held-quantity, and payload mirror fields all read that same dimension

#### Scenario: A composition supplies its mirror dimension

- **WHEN** a composition root configures which dimension the legacy scalar mirror tracks
- **THEN** that dimension is used for the mirror in that composition
- **AND** no other composition's dimension name appears in it

#### Scenario: A claim names another domain's dimension as an attribute

- **GIVEN** a composition whose mirror dimension and unit claim keys do not include
  `gpu_count`
- **WHEN** a claim requires `gpu_count` equal to a resource's unit total
- **THEN** the resource does not match, because the unit total is a matchable fact
  only under the composition's own mirror dimension

### Requirement: A declaration's attributes cannot restate its identity

A capacity authority MUST refuse a declaration whose attributes use a key naming one
of the declaration's own fields: the resource id, pool, host, resource type, or
resource subtype. Those are declaration fields, and an attribute of the same name
would be a second, disagreeing statement of the same fact. Wherever claims are
matched against a resource, its declaration fields MUST take precedence over any
attribute of the same name, so a stored declaration written before this rule
cannot change its own identity for matching.

#### Scenario: A registration puts the host in attributes

- **WHEN** a registration request's attributes include `host_id`
- **THEN** it is refused as invalid and no declaration is written or changed

#### Scenario: A stored declaration carries a conflicting attribute

- **GIVEN** a stored declaration whose host is `kvm1` and whose attributes name
  `host_id` as `kvm9`
- **WHEN** a claim requires `host_id` `kvm1`
- **THEN** the declaration matches, and a claim requiring `kvm9` does not

### Requirement: A capacity resource does not move pools under live obligations

A capacity resource MUST NOT be reassigned from one Resource Pool to another while
it has a live capacity obligation — a hold, a reservation, an assignment, or a
workload — whose authority is resolved through its pool. A reassignment request in
that state MUST be refused, and the resource MUST remain in its current pool.

A live capacity obligation is a reservation in a capacity-holding state whose
capacity is debited against the resource or whose settlement assignment names it.
Every running workload holds such a reservation, so the site authority enforces this
rule without consulting fulfillment state.

A reservation's pool is resolved through the resource's current pool rather than
recorded on the reservation, so reassignment would otherwise rewrite the authority
underneath an existing obligation without that obligation changing. This applies to
every reassignment, including moving a resource to a pool declaring a different
provider or different capacity backing.

#### Scenario: A resource with a live reservation is reassigned

- **WHEN** a reassignment is requested for a capacity resource holding a live reservation
- **THEN** the request is refused and the resource remains in its current pool

#### Scenario: A resource assigned to a reservation is reassigned

- **WHEN** a reassignment is requested for a capacity resource a held reservation has
  been assigned to for settlement, though its capacity was debited elsewhere
- **THEN** the request is refused and the resource remains in its current pool

#### Scenario: A drained resource is reassigned

- **WHEN** a reassignment is requested for a capacity resource with no live capacity obligation
- **THEN** the reassignment succeeds

### Requirement: A reservation's lease tail is written once

The site authority MUST record a reservation's executor target once, written in the
transaction of the caller that records it, without changing the reservation's state or
window and without a capacity event. A recorded target MUST NOT be replaced, and none is
recorded on a `released` or `force_released` reservation. The create and release handles
are lifecycle evidence, and a recorded create handle MUST NOT be replaced.

#### Scenario: A target is recorded on a committed reservation

- **WHEN** a target is recorded on a reservation `commit` has made `leased`
- **THEN** the reservation records it, and its state and window are unchanged

#### Scenario: A different target is recorded later

- **WHEN** a target is recorded on a reservation that already records another
- **THEN** the recorded target is kept

#### Scenario: The recording transaction rolls back

- **WHEN** the caller's transaction that recorded a target rolls back
- **THEN** the reservation records no target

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

### Requirement: Lease truncation neither resurrects nor extends a lease

Ending a lease early MUST only move its lease end earlier. A truncation naming an end later
than the current one MUST be refused. A truncation of a `reserved`, `releasing`,
`release_failed`, or `unmanaged` reservation MUST be refused and MUST NOT change its state:
an uncommitted hold is ended by releasing it, not by truncation. Once a lease is committed,
truncation is the only operation that moves its end.

#### Scenario: A storefront ends an uncommitted hold

- **WHEN** a settlement terminates while its reservation is still `reserved`
- **THEN** the storefront's release frees the hold, and the storefront does not truncate it

#### Scenario: A releasing lease is truncated

- **WHEN** a caller truncates a reservation whose release is in flight
- **THEN** the truncation is refused, and the reservation stays `releasing` with its
  release handle

#### Scenario: A truncation names a later end

- **WHEN** a caller truncates a lease to an end after its current end
- **THEN** the truncation is refused, and the lease end is unchanged

### Requirement: Capacity-definition import has a thin typed client

The capacity-definition import the provisioning service hosts MUST be callable through the
site capability's thin client, which carries its own request and response models and its
own route contract, held in step with the server's by the server-and-client parity test,
so a caller installs no persistence package to import definitions.

#### Scenario: An operator imports capacity definitions

- **WHEN** an operator imports a capacity-definition document through the site client
- **THEN** the request is signed from the site client's own contract, and the parity test
  fails if the server's contract for that route differs

### Requirement: Reservation supersede and the release guard

A negotiated shape change to an already-reserved capacity hold MUST NOT mutate the existing `CapacityReservation` or any settlement assignment already bound to it in place. `CapacityLedgerService.resize_reservation` supersedes it instead: one atomic transaction releases the old reservation, evaluates the new shape's candidacy as if the old hold had already cleared, reserves the new shape under a new `capacity_reservation_id`, and commits or rolls back all of it together. A new shape with no eligible candidate leaves the old reservation exactly as it was — still held, never released — rather than losing it. `resize_reservation` is a single self-managed-session method; it is not composed into a larger caller transaction.

The site authority reclaims capacity from a reservation in exactly three internal paths: a lapsed TTL hold, a terminal release, and a resize's supersede step. Each of these MUST consult an optional `CapacityReleaseGuard`, a `Protocol` this package defines without referencing fulfillment types, in the same transaction and with the same session as the reclaim. The guard answers whether the reservation's capacity may be freed and MAY abandon a not-yet-dispatched settlement assignment in that session; it MUST NOT commit the session. A refused reclaim MUST change nothing: a refused release returns no reservation, a refused resize leaves the old reservation held and unmodified, and a refused TTL lapse leaves the hold for a later sweep. A release of an already-released reservation still offers the guard the reservation, for its abandonment, and returns the released record. `market_site` MUST NOT import `market_fulfillment` to implement the guard, including under `TYPE_CHECKING`; the concrete implementation is supplied at composition time and alone decides what proves the capacity free. A composition that supplies no guard frees capacity on every reclaim. A release recorded as forced is an operator's override after verifying the host and MUST NOT consult the guard.

#### Scenario: Resize evaluates the new shape as if the old hold already cleared

- **WHEN** a reservation is resized to a new shape that only fits once the old reservation's own held capacity is released
- **THEN** the resize succeeds, because release and re-evaluation happen inside the same transaction rather than as two independently committed steps

#### Scenario: Resize rolls back when the new shape is unavailable

- **WHEN** no candidate satisfies the new shape
- **THEN** the whole transaction rolls back and the old reservation remains held, unmodified, with no abandonment applied

#### Scenario: Capacity reclaim always consults the guard

- **WHEN** a TTL hold lapses, a reservation is released, or a resize supersedes a reservation
- **THEN** the configured `CapacityReleaseGuard`, if any, is consulted for the affected `capacity_reservation_id` in the reclaiming transaction, whether or not a settlement assignment exists for it

#### Scenario: The guard refuses a release

- **WHEN** a caller releases a reservation whose capacity the guard does not permit freeing
- **THEN** the release returns no reservation, the reservation keeps its state and capacity, and no settlement assignment is abandoned

### Requirement: Unambiguous capacity reservation identity

Cross-domain contracts and schemas MUST use `capacity_reservation_id` instead
of the ambiguous `allocation_id`. Capacity reservations, pools, physical
resources, fulfillments, and provisioned resources MUST use globally unique
opaque identifiers, while ownership remains explicit through `site_id` or an
equivalent authority field rather than being inferred by parsing identifiers.

#### Scenario: Reservation routed to owning site
- **WHEN** the storefront invokes scheduling or fulfillment for a capacity
  reservation
- **THEN** it sends the request only to the provisioning authority that owns
  that reservation

### Requirement: Scheduling requirements remain within reserved capacity

Scheduling requirements MAY be smaller than the admitted reservation but MUST
NOT exceed it in any governed dimension. Reservation admission and scheduling
eligibility MUST use the same shared feasibility predicate.

#### Scenario: Smaller scheduled shape
- **WHEN** a reservation contains more capacity than the requested scheduling
  shape
- **THEN** scheduling may select an eligible resource without increasing the
  reservation

#### Scenario: Scheduling exceeds reservation
- **WHEN** any requested scheduling dimension exceeds the capacity reservation
- **THEN** scheduling is rejected before resource assignment

### Requirement: A site authority answers an unroutable request by what failed to match

The site kit's authentication middleware MUST answer a request that resolves to no route
contract, without signing it, with 404 when no contract names its path, 405 naming the
allowed methods when a contract names its path under another method, and 400 naming the
field when its route's body resource cannot be bound. The middleware MUST resolve a request
against the one ordered table it is given, the first matching contract deciding, so no
request is claimed by two contracts. The site client MUST report an answer carrying no
response authentication as unauthenticated, with its status, and the report MUST contain
no part of the response body, no header value, and no credential.

#### Scenario: A known path is requested with another method

- **WHEN** a signed request uses a method no contract binds to a path a contract names
- **THEN** the authority answers an unsigned 405 whose `Allow` names the contract's method

#### Scenario: The site client receives an unauthenticated answer

- **WHEN** the site client receives an answer with no response authentication
- **THEN** it fails closed and reports the status and that the answer was unauthenticated

### Requirement: Lease end intent is recorded with its transition

The site MUST record an immutable `lease_ended` event atomically with every transition establishing a lease's intended end, before teardown ([`adversarial-design.md`, "Intent and outcome are separate records"](../../../docs/guidance/engineering/adversarial-design.md#intent-and-outcome-are-separate-records)). It MUST carry stable event identity, reservation and site identities, effective instant, cause, source state, caller or failure reason when applicable, and the claimed deadline and its phase when a site deadline caused the end.

#### Scenario: An undelivered reservation ends directly

- **WHEN** release proves that nothing was dispatched and frees a reservation without entering `releasing`
- **THEN** the same transaction records its `lease_ended` event with the established instant and source state

#### Scenario: Release fails before teardown

- **WHEN** the lease lifecycle records an end intent but cannot establish safe physical release
- **THEN** it records the end and failure cause durably while capacity remains held under the existing release guard

#### Scenario: An operator force-releases

- **WHEN** an operator force-releases a reservation after external verification
- **THEN** that transition records its own attributable report without rewriting any prior intended-end event

#### Scenario: Termination is repeated

- **WHEN** a caller repeats a termination whose ending transition has already committed
- **THEN** the existing event identity and payload remain unchanged

### Requirement: Every ending transition records one event

Expiry, termination, direct release, release failure and force-release MUST each record a `lease_ended` event, and a repeated transition MUST NOT create another. The cause set MUST admit causes a site deadline adds without changing the event contract.

#### Scenario: Force-release is repeated

- **WHEN** an operator force-releases the same lease twice
- **THEN** the second call returns the force-release event and creates no other event; earlier intended-end events remain unchanged

### Requirement: The resource-pool projection is built from capacity declarations and offers only a usable host

The resource-pool projection SHALL enumerate every capacity declaration and SHALL
NOT read host connection information. Each projected entry's Physical Resource
identity, pool, resource type and subtype, capacity, reported availability, and
attributes SHALL come from its declaration alone.

Each entry's `enabled` state SHALL be the declaration's own `enabled`, except that
a declaration in a backed pool whose provider needs a host, and which has no
usable host as admission judges it, SHALL project as not enabled. That judgement
SHALL read of hosts only the identifiers of those taking new delivery, as the
composition supplies them. A declaration in an unbacked pool, or in a pool whose
provider needs no host, SHALL project its own `enabled` whatever host it names or
whether it names one. The site authority SHALL judge a pool that delivers no
offering mode as unbacked, as admission does, since an unbacked pool delivers
none, and SHALL NOT read a pool's backing for this judgement. A domain publication view SHALL be built from the
declaration with this projected `enabled` state, so a view that reports
availability reports a declaration with no usable host as unavailable.

A generic projected entry SHALL NOT carry host connection identity: no host
identifier, connection address, or tenant-facing address. A domain publication
view MAY carry the host its declaration names where that domain sells a specific
host.

#### Scenario: A declaration names no host in an unbacked pool

- **GIVEN** a capacity declaration in an unbacked pool that names no host
- **WHEN** the resource-pool projection is produced
- **THEN** the declaration appears with its declared capacity, attributes,
  Physical Resource identity, and its own `enabled` state

#### Scenario: A backed declaration names no host where its provider needs one

- **GIVEN** an enabled capacity declaration in a backed pool whose provider needs
  a host, naming no host
- **WHEN** the resource-pool projection is produced
- **THEN** the declaration appears with its declared capacity, attributes, and
  Physical Resource identity, and is projected not enabled

#### Scenario: A pool delivers no offering mode

- **GIVEN** an enabled capacity declaration in a pool whose provider needs a
  host and which declares no deliverable offering mode, naming a host not taking
  new delivery
- **WHEN** the resource-pool projection is produced
- **THEN** the declaration projects its own `enabled` state, as an unbacked
  pool's does

#### Scenario: A declaration names an unregistered host

- **GIVEN** an enabled capacity declaration in a backed pool whose provider needs
  a host, naming a host that has no registered host record
- **WHEN** the resource-pool projection is produced
- **THEN** the declaration appears and is projected not enabled

#### Scenario: A generic entry carries no host connection identity

- **GIVEN** a capacity declaration naming a registered host that has a
  connection address and a tenant-facing address
- **WHEN** the resource-pool projection is produced
- **THEN** the entry's attributes carry neither the host identifier nor either
  address

#### Scenario: A disabled host projects its declaration not enabled

- **GIVEN** an enabled capacity declaration in a backed pool whose provider needs
  a host, naming a registered host that is disabled
- **WHEN** the resource-pool projection is produced
- **THEN** the entry is projected not enabled, and a bare-metal publication view
  built for it reports itself unavailable

#### Scenario: A disabled host is enabled again

- **GIVEN** an enabled declaration projected not enabled because its host was
  disabled
- **WHEN** the host is enabled and the projection is produced again
- **THEN** the entry is projected enabled, with its derivation identity unchanged

### Requirement: Every capacity surface offers only a declaration with a usable host

The capacity-bucket projection and the advisory snapshot SHALL leave out a
declaration that the resource-pool projection projects as not enabled for want of
a usable host, as they leave out a disabled declaration. The site authority SHALL
state each declaration's offered `enabled` state, its own `enabled` and the
usable-host rule together, in one read that takes the declarations and the hosts
taking new delivery in the same transaction, and both projections and the
snapshot SHALL be built from that read. The administrative
listing of capacity declarations SHALL report each declaration's own `enabled`
state, so an operator sees what they declared. A change of a host's enabled state
or registration SHALL NOT itself record a capacity event or advance the capacity
version; a projection whose contents the change alters SHALL advance its
revision and digest when it is next produced.

#### Scenario: A host is disabled

- **GIVEN** an enabled declaration in a backed pool whose provider needs a host,
  naming a host that is then disabled
- **WHEN** the capacity-bucket projection and the snapshot are produced
- **THEN** neither includes the declaration, and the capacity-bucket projection's
  revision and digest advance

#### Scenario: An operator lists capacity declarations

- **WHEN** an operator lists capacity declarations while a declaration's host is
  disabled
- **THEN** the listing reports the declaration's own `enabled` state

#### Scenario: A host's state changes

- **WHEN** a host is enabled, disabled, or registered
- **THEN** no capacity event is recorded and the capacity version is unchanged

### Requirement: Activation records its instant once and changes nothing else

Activation MUST be admissible only for a lease: a `leased` reservation with a lease end. Where `activated_at_utc` is null it MUST write it in one transaction; where set, it MUST return the reservation unchanged. From any other state, and on a `leased` reservation with no lease end, it MUST be refused with nothing written. It MUST NOT change state or window, record a capacity event, or alter admission. It MUST answer 200 with the recorded reservation, 404 for an unknown one, and 409 when refused, naming the state, or for a reservation with no lease end saying that it has no lease tail.

#### Scenario: A leased reservation is activated

- **WHEN** activation is requested for a `leased` reservation with no `activated_at_utc`
- **THEN** the site records the instant from its own clock and returns the reservation with it
- **AND** the lease's state, start and end are unchanged and no capacity event is recorded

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

### Requirement: Activation is addressed by reservation identity alone

An activation request MUST name only the reservation, by its `capacity_reservation_id`, and MUST carry no payment fact, billing kind, target time or instant. The instant MUST be the site's, whatever time the caller acted.

#### Scenario: A storefront activates a lease

- **WHEN** a storefront activates a lease through the site's capacity API
- **THEN** the request carries the reservation identity and nothing else, and the recorded instant is the site's clock at the transition

### Requirement: Reserve replay is keyed by the deal's placement

Every reserve MUST carry `placement_key`, a required field of the reserve request beside `claim` and `deal_ref`, naming one placement: `<negotiation_id>:<placement>` for a deal's placements, and a key derived from the administrator's own request for an administrator reserve. A reserve without it MUST be refused as malformed with nothing written. An exact replay under a recorded key MUST return the recorded reservation in its current state, held, committed or released, and MUST NOT admit new capacity; a replay under the key that changes the claim, pool, site, offering mode or lease window MUST be refused with nothing written ([`adversarial-design.md`, "A retry is the same request"](../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)).

#### Scenario: A lost reserve acknowledgement is replayed

- **WHEN** a storefront repeats a reserve under `neg-4c1e:settlement` after the first answer was lost
- **THEN** the site returns the reservation the first call created, and admits nothing new

#### Scenario: A replay changes the request

- **WHEN** a reserve under a recorded placement key asks for a different lease window
- **THEN** the site refuses it and writes nothing

#### Scenario: A lapsed hold is replaced by another placement

- **WHEN** the reservation recorded under `neg-4c1e:hold` has expired and a reserve under `neg-4c1e:settlement` arrives
- **THEN** the site admits the settlement placement as a new reservation, and a replay under `neg-4c1e:hold` still returns the expired one

#### Scenario: A reserve names no placement

- **WHEN** a reserve request carries no `placement_key`
- **THEN** the site refuses it as malformed and admits nothing

### Requirement: A capacity reservation is stored apart from its host, pool, and assignment

The site-capacity schema MUST name a reservation `CapacityReservation`,
keyed by `capacity_reservation_id`, with explicit site ownership and
globally unique identifiers. It MUST keep host identity, pool membership,
reservable capacity, and settlement-resource assignment separate.

#### Scenario: A reservation is assigned a resource

- **WHEN** a capacity reservation is assigned a settlement resource
- **THEN** the reservation is a `CapacityReservation` keyed by its globally unique
  `capacity_reservation_id`, and the assignment is recorded on the reservation, apart
  from the host record that holds the host's identity and the capacity record that
  holds its pool membership and reservable capacity

### Requirement: Requested offering mode is required and bounded by the pool

Every capacity probe and reservation claim MUST carry a non-empty canonical `offering_mode` naming the requested offering mode, and that key MUST be required. It is the same value a Resource Pool declares as deliverable, the same value the durable listing binding records, and the same value the published listing carries; no surface may name it `executor_kind`, `offering_type`, or `virtualization_type`. The site authority MUST persist that exact value on the Capacity Reservation and MUST NOT infer it from `host_id`, `physical_host_id`, resource kind, market name, matched-resource attributes, or any default. A matching Resource Pool MUST currently declare the requested mode before a new hold is created.

The claim's site-inventory discriminator remains a separate field and a separate axis. Naming the offering mode consistently MUST NOT merge the two.

`executor` MUST NOT be used as vocabulary for the offering mode, for the machine, or for the delivery handler. The machine is a host, the handler is a provider, and the mode is an offering mode.

#### Scenario: Claim omits the requested mode

- **WHEN** a capacity probe or reservation claim omits `offering_mode`
- **THEN** the site authority rejects it before matching resources and does not infer `vm` from a matched resource

#### Scenario: Claim names the requested mode under a retired key

- **WHEN** a capacity probe or reservation claim carries the requested mode under `executor_kind`
- **THEN** the claim is treated as carrying no offering mode and is refused

#### Scenario: Pool does not declare the requested mode

- **WHEN** a Physical Resource matches the requested shape but its Resource Pool does not declare the claim's offering mode
- **THEN** reservation is refused with the mode and pool identified before a Capacity Reservation or debit exists

### Requirement: A reservation's release handle has a single name

A Capacity Reservation MUST represent its durable release handle, when it has
one, only as `release_job_id`, regardless of the reservation's offering mode. The
handle is absent until release begins. The site authority MUST NOT write a
domain-prefixed mirror of it. Every lease contract that publishes a release
handle MUST name it `release_job_id`. Only the lease lifecycle writes the handle;
no lease route accepts one.

A reservation's pool, offering mode, and teardown path differ by domain, but the
handle a caller follows to observe release does not, so one name serves every
offering mode that shares the reservation table.

#### Scenario: A VM reservation begins releasing

- **WHEN** the compute lifecycle records the release job for a reservation whose offering mode is the VM mode
- **THEN** the reservation's `release_job_id` is set and no second, VM-named field is written

#### Scenario: A lease is read through either adapter

- **WHEN** a VM lease or a bare-metal lease is read, through the compute family's one lease surface that serves both
- **THEN** the release handle is published as `release_job_id` and under no other name

#### Scenario: An operator corrects a lease's release handle

- **WHEN** an operator wants to change a lease's release handle
- **THEN** no lease route accepts one: the handle is written only by the lease lifecycle, and a lease that cannot be released is repaired by retry-release or force-release

### Requirement: A lease records its activation instant

A reservation MUST carry a nullable `activated_at_utc`, written only by activation as an ISO-8601 UTC instant from the site's clock ([`adversarial-design.md`, "A decision about time is made on its authority's clock"](../../../docs/guidance/engineering/adversarial-design.md#a-decision-about-time-is-made-on-its-authoritys-clock)). Whether the site has recorded a lease's activation MUST be derived from it and stored nowhere else. Null MUST mean only that no activation is recorded: on a reservation that predates the column it says nothing about whether the resource was delivered, and no consumer may treat it as evidence that it was not.

#### Scenario: The instant is read

- **WHEN** a reservation is read through the site's reservation view
- **THEN** it carries `activated_at_utc`, null until activation and the recorded instant after it

### Requirement: The site decides by its process's time source

The site MUST read every instant it records or compares — hold expiry, lease due, activation, release requests and lease-ended reports — from the time source of the process hosting it, and MUST supply from that source every stored time its logic reads. In each process that hosts the site ledger, the provisioning service and the API-credits service, the site's decisions MUST follow that process's injected time when it is configured.

#### Scenario: A hold expires at the set instant

- **WHEN** a hold with expiry 1794822300 sits in a site whose process is injected at 1794822299, and the process is set to 1794822300
- **THEN** the next sweep lapses the hold, and no wall-clock passage before the set does

### Requirement: A site authority admits the administrator on every route

A site authority MUST admit the `admin` role on every route contract it serves, beside the roles the contract names, without each contract enumerating it, since every reservation, declaration and ledger entry it holds is its operator's. A contract MUST name at least one caller role, or none for a route the administrator alone may call. The administrator's role MUST be held by the operator's own principals; a service component calls under its own role.

#### Scenario: The administrator calls a seller route

- **WHEN** a request signed under the `admin` role by an active administrator principal calls a capacity route whose contract names only `seller`
- **THEN** it is authorized

#### Scenario: A route the administrator alone may call

- **WHEN** a request signed under the `seller` role calls the capacity definitions import, whose contract names no caller role
- **THEN** it is refused, and the same request under the `admin` role is authorized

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

### Requirement: The site's ending and release transitions record their events

Every transition that records a `lease_ended` event MUST also record a `site.lease_ended` event, keyed on the reservation and the transition's key, carrying that payload as its `details`, in the same transaction, through the event recorder its composition injects. A release that frees a reservation's capacity MUST record a `site.capacity_released` event, keyed on the reservation, with whether it was forced, whether the reservation was `release_failed` before it, and whether the lease lifecycle made it through the site authority port rather than a caller of the site's release route, in the same transaction.

#### Scenario: A lease ends

- **WHEN** a lease's ending transition commits
- **THEN** its immutable `lease_ended` record and one `site.lease_ended` event carrying the same payload exist, and a repeated transition records neither again

#### Scenario: An operator force-releases a lease left release_failed

- **WHEN** an operator force-releases a reservation that was `release_failed`
- **THEN** the release records one `site.capacity_released` event whose `forced` and `after_release_failure` attributes are true

#### Scenario: A caller of the site's release route releases a reservation

- **WHEN** a reservation is released through the site's release route rather than by the lease lifecycle
- **THEN** its `site.capacity_released` event's `lease_lifecycle` attribute is false, as it is true for a release the lease lifecycle makes

#### Scenario: A release is refused by its guard

- **WHEN** the release guard refuses to free a reservation's capacity
- **THEN** no `site.capacity_released` event is recorded

### Requirement: A failing transition records a caller's prepared event

The site's release-failure transition MUST accept an optional prepared event from its caller and record it in the transition's transaction without interpreting its kind. A transition the site refuses MUST record no event.

#### Scenario: A release failure is recorded

- **WHEN** the lease lifecycle records a release failure with a prepared event and the site accepts the transition
- **THEN** the reservation is `release_failed` and the prepared event is recorded in the same transaction

#### Scenario: A stale release failure is refused

- **WHEN** the lease lifecycle records a release failure with a prepared event for a reservation an operator has since force-released
- **THEN** the site refuses the transition and no event is recorded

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
