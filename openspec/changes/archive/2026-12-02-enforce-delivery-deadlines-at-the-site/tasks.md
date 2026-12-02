# Tasks

Each package suite named below runs through its own Makefile (`make -C <package> test`,
or the root aggregate target that runs it), never a hand-written `uv run pytest`
(`docs/guidance/repository/test-targets.md`). Every section ends with
`change-workflow run pre-commit enforce-delivery-deadlines-at-the-site` passing, which
runs the repository's functional checks for a commit outside the inert paths.

## 1. The pool's delivery deadline and its resolution

Delivers the `delivery_deadline_seconds` tag's three states, its validation on both write
surfaces, the providers' declared defaults, and the resolved value `ResourcePoolFacts`
reports (D3; `resource-pool-management`'s "A pool states its delivery deadline, nothing,
or none", "Providers declare a default delivery deadline" and "The pool authority answers
the site's pool facts"). Touches `kit/resource-pools-contracts`, `kit/resource-pools`,
the VM and bare-metal provisioning adapters, the provisioning service's composition and
the API-credits service's composition.

- [x] 1.1 Add the tag's shared validation beside the hold and SLA preferences in
  `kit/resource-pools-contracts/src/market_resource_pools_contracts/hints.py`: a positive
  whole number of seconds or the word `none`; zero, negatives, fractions, null, booleans
  and other strings refused. Call it from both write surfaces —
  `_require_valid_policy_tags` (`pools.py`, used by `PoolCreate`, `PoolReplace` and
  `PoolUpdate`) and `_validate_document` in
  `kit/resource-pools/src/market_resource_pools/service.py`. Verify with unit tests in
  `kit/resource-pools-contracts` over every refused form and both accepted forms, and a
  library-integration test in `kit/resource-pools` that a refused write through the API
  model and through document import leaves the stored pool unchanged (D3, "Validation";
  scenario "A malformed value is written").
  Done. `validate_delivery_deadline` and `stated_delivery_deadline` in `hints.py`
  (`DELIVERY_DEADLINE_SECONDS_POLICY_TAG`, `NO_DELIVERY_DEADLINE`), called by
  `_require_valid_policy_tags` and `_validate_document` (code `invalid_delivery_deadline`).
  Unit (`test_hints.py`, `test_pool_models.py`: both accepted forms, every refused form) and
  library integration (`test_resource_pool_service.py`,
  `TestDeliveryDeadlineOnBothWriteSurfaces`) — passed; `change-workflow run test-before`
  failed the refusals at `a3febb9dd`. A stored value the check refuses reads as nothing
  stated (design, "Implementation notes").
- [x] 1.2 Add the resolution: `StoredPoolFacts` gains the pool's resolved delivery deadline
  (seconds or none), and `ResourcePoolFacts` takes the composition's provider defaults as
  data beside its host requirement and resolves a stated number, nothing (the provider's
  default, or none where the provider declares none) and `none`
  (`kit/resource-pools/src/market_resource_pools/pool_facts.py`). Export the resolver so
  the projection (section 4) uses the same function. Verify by extending
  `kit/resource-pools/tests/integration/test_pool_facts.py` (library integration) with the
  scenarios "A pool states a number", "A pool states nothing", "A pool states none", "Two
  pools of one site differ", "A pool of a provider with no default states a number", "A
  pool stating no delivery deadline, under a provider default" and "A composition
  supplying no provider default" (D3; `resource-pool-management` deltas).
  Done. `resolve_delivery_deadline` and `ProviderDeliveryDeadlines` in
  `kit/resource-pools/src/market_resource_pools/delivery_deadline.py`, exported from
  `market_resource_pools`; `ResourcePoolFacts` takes `delivery_deadlines` beside
  `host_requirement`, and `StoredPoolFacts` gains `delivery_deadline_seconds` (a missing
  pool resolves none). Unit (`test_delivery_deadline.py`) and library integration
  (`test_pool_facts.py`, the listed scenarios; the no-default provider's write is 1.1's
  check) — passed.
- [x] 1.3 Declare each provider's default as adapter data beside `HOST_REQUIREMENT`: VM
  1800 seconds in `domains/vms/provisioning/adapter/src/vm_provisioning_adapter/bundle.py`,
  bare metal 7200 in
  `domains/bare_metal/provisioning/adapter/src/bare_metal_provisioning_adapter/bundle.py`,
  each exported through its `runtime.py`. Merge them in
  `provisioning/compute/service/src/compute_provisioning_service/container.py` as the host
  requirements are merged and hand the result to `ResourcePoolFacts`; the API-credits
  composition (`domains/apicredits/service/src/apicredits_service/container.py`) and
  `provisioning/compute/service/examples/lease_end_first_use.py` supply none. Verify with
  a unit test in each adapter that its declaration states its value, and a test in the
  provisioning service's unit suite that the merged declarations reach the reader
  (scenarios "The compute providers' defaults", "A quota provider declares none", "A
  provider's default changes").
  Done. `DEFAULT_DELIVERY_DEADLINE` in each bundle (VM 1800, bare metal 7200), exported
  through each `runtime.py`; the container merges them (`_merge_delivery_deadlines`, sharing
  `_merge_provider_declarations` with the host requirement) into the `delivery_deadlines`
  handed to `ResourcePoolFacts`; the API-credits composition and the example build it with
  none. Unit: each adapter's `tests/unit/test_bundle_declarations.py`, the provisioning
  service's `test_authority_composition.py`, the API-credits `test_composition.py` —
  passed.
- [x] 1.4 Verification point: `make -C kit/resource-pools-contracts test`, `make -C
  kit/resource-pools test`, both adapters' suites, `make -C provisioning/compute/service
  test` and `make -C domains/apicredits/service test` pass (unit and library integration).
  End-to-end: none exercises the tag directly; every VM and bare-metal lane pool states
  nothing and so resolves its provider's default from here on, which sections 2–4 make the
  site act on.
  Done: `kit/resource-pools-contracts` 563, `kit/resource-pools` 147, the VM adapter 302,
  the bare-metal adapter 146, the provisioning service 704 and the API-credits service 148
  passed. End-to-end: no lane pool states the tag, so each resolves its provider's
  default.

## 2. The site records the activation deadline at commit

Delivers the nullable `activation_deadline_utc`, the pool fact the port gains, the commit's
accepted deadline with its decision transaction, anchor, ceiling and repeat rule, and the
deadline on the reservation view and the commit's answer (D1, D5's views; `site-capacity`'s
"Commit records an activation deadline on the site's own clock", "Commit begins a lease
once and never resurrects one" and "The site authority reads pool facts through an
injected port"). Touches `kit/site` and both hosting services' migration chains.

- [x] 2.1 Append the nullable `activation_deadline_utc` column to the shared site schema
  (`kit/site/src/market_site/migrations.py`, `kit/site/src/market_site/db.py`), applied by
  the provisioning service's chain
  (`provisioning/compute/service/src/compute_provisioning_service/db/migrations.py`) and the
  API-credits service's (`domains/apicredits/service/src/apicredits_service/db/migrations.py`).
  Coordinate the migration's order with `capacity-reservation-lifecycle-hardening` if it has
  landed. Verify with each hosting service's migration chain test: a lease migrated from the
  `marketplace-v0.4.0` schema carries none (scenario "A lease predates the deadline";
  `docs/guidance/repository/migration-chain-tests.md`).
  Done. `RESERVATION_ACTIVATION_DEADLINE` (`20261201_001_reservation_activation_deadline`)
  in `market_site.migrations.MIGRATIONS`, which both chains compose;
  `capacity-reservation-lifecycle-hardening` had not landed. Migration chain: the
  provisioning service's `test_a_0_4_0_lease_carries_no_activation_deadline` and the
  API-credits service's `TestTheActivationDeadline` — passed. `DEPLOYMENT_AND_CONFIG.md`'s
  list of migrations after the baseline names it.
- [x] 2.2 Add the resolved delivery deadline to `PoolFacts` in
  `kit/site/src/market_site/pool_facts.py` and to `kit/site/tests/pool_facts_double.py`, so
  `provisioning/compute/service/tests/unit/test_authority_composition.py` holds
  `StoredPoolFacts` to the new member. Verify that composition test passes (D3, "The
  resolved value is a pool fact").
  Done: `PoolFacts.delivery_deadline_seconds` and the double's `PoolRecord` field (default
  none); the composition test passes.
- [x] 2.3 Commit: `CommitRequest` (`kit/site/src/market_site/http_models.py`) gains the
  optional `delivery_deadline_seconds`, passed through `router.py` to `ledger.commit`. A
  first commit opens `_begin_decision_transaction`, reads the pool of the bucket the
  reservation is bound to through the port in that session, refuses an accepted deadline
  above the pool's resolved value with `CapacityConflictError` (409) and nothing written,
  and records the later of its own instant (the process's time source) and the lease start
  plus the accepted value, else the pool's; a commit naming no lease end records none. A
  repeated commit returns the reservation unchanged without reading the pool's deadline
  (D1). Verify with library-integration tests in `kit/site/tests/integration/test_ledger.py`
  for every scenario of the commit requirement ("A commit carries the deal's accepted
  deadline", "A lease starts after the commit", "A late settlement commits a lease whose
  start has passed", "A commit carries no accepted deadline", "A commit carries a deadline
  to a pool that resolves none", "A commit carries no deadline to a pool that resolves
  none", "A quota commit names no lease end", "The pool was lengthened after the deal was
  accepted", "A commit is repeated after the pool changes", "The pool was shortened below
  the deal's accepted deadline"), "Commit reads the pool's resolved delivery deadline in its
  own transaction", a rebinding to a bucket in another pool leaving the deadline unchanged,
  and an application-integration case through the typed client in
  `kit/site/tests/integration/test_capacity_routes.py` that the refused commit answers 409.
  Done. `CommitRequest.delivery_deadline_seconds` is a `StrictInt` above zero;
  `ledger.commit` opens `_begin_decision_transaction`, and `_activation_deadline` reads the
  bound bucket's pool, refuses above its value (409), and records in UTC the later of the
  commit instant and the lease start plus the accepted value, else the pool's; a repeat
  reads no pool; a deadline past what a `datetime` holds is refused as a conflict (design,
  "Implementation notes"). `SiteCapacityClient.commit` takes the argument. Library
  integration (`test_ledger.py`: each listed scenario, a lease with no negotiated start,
  activation, truncation and rebinding leaving the deadline, the pool read holding off
  other writers, and `test_a_repeated_commit_returns_the_recorded_deadline_judged_against_nothing`
  after a pool change and a clock step) and through the typed client
  (`test_capacity_routes.py`: the refused commit 409 with the reservation `reserved` and no
  deadline; malformed values 422) — passed.
- [x] 2.4 The site's reservation view carries `activation_deadline_utc`, null where none is
  recorded, so the commit's answer carries it; `kit/site-client`'s reservation model
  (`kit/site-client/src/market_site_client/client.py`) passes it through. Verify with a
  route test in `test_capacity_routes.py` that the commit's signed answer carries the
  recorded deadline, and a `kit/site-client` test that the client's result keeps it (D5,
  last bullet).
  Done: `_reservation_payload` carries `activation_deadline_utc`. Library integration
  (`test_capacity_routes.py`, the verified commit answer) and unit (`kit/site-client`'s
  `test_opacity.py`: sent, omitted when none, returned) — passed.
- [x] 2.5 Verification point: `make -C kit/site test`, `make -C kit/site-client test`, the
  provisioning service's and the API-credits service's migration chain tests, and
  `make -C provisioning/compute/service test` pass (library integration, application
  integration through the typed client, migration chain). End-to-end: every VM and
  bare-metal lane deal now commits with a recorded deadline (`e2e_deal`,
  `e2e_vm_payment_deal`, `e2e_vm_payment_purchase`, `e2e_bare_metal_mock_deal`,
  `e2e_bare_metal_payment_deal`); their passing shows the commit still succeeds for every
  lane deal.
  Done: `kit/site` 452, `kit/site-client` 70, the API-credits service 149 and the
  provisioning service 705 passed, their chain tests among them. End-to-end: validation's
  pipeline run.

## 3. The due read and the expiry claim on every path out of `leased`

Delivers the deadline-due read, the observed values every transition out of `leased`
checks, and the end report a failure out of `leased` records first (D1's due instant, D2,
D5's first-report rule; `site-capacity`'s "An unactivated lease is due at its activation
deadline" and "The lease lifecycle's writes are conditional transitions"). Touches
`kit/site`.

- [x] 3.1 `list_lease_due` returns a lease with a deadline and no activation at or after the
  earlier of its deadline and its end, and returns, for each due lease, its end, its
  deadline and whether an activation was recorded (`kit/site/src/market_site/ledger.py`).
  Verify with library-integration tests for the scenarios "A storefront stops before
  delivery", "A lease was activated before its deadline", "A lease with no deadline was
  never activated" and "A reservation overlaps a lease past its deadline" (admission still
  accounts it), and a lease due at exactly its deadline instant.
  Done. `list_lease_due` takes the earlier of the end and, for an unactivated lease, the
  deadline; `market_site.LeaseObservation.of` builds the observed values from the view.
  Library integration (`kit/site/tests/integration/test_lease_due_claim.py`: due at the
  deadline instant and not a second before; a stopped storefront's lease due; activated
  and no-deadline leases due at their end; an overlapping reserve refused until the lease
  is released) — passed.
- [x] 3.2 `release(lease_lifecycle=True)`, `record_release_failed` and `begin_releasing`
  each take the optional observed values; when given, any difference refuses the
  transition inside the serialized transaction with nothing written, no event, no outbox
  entry and no report. The `SiteAuthorityPort` wrappers in
  `kit/site/src/market_site/authority.py` (`record_release_success`,
  `record_release_failure`, `begin_release`) carry them. Verify in `kit/site`'s library
  integration suite, in both orders on each of the three transitions: "Activation wins
  against a stale due read", "Activation wins against a stale direct release", "Expiry wins
  against activation", "A truncation falls between the due read and the claim", and a
  transition made without observed values conditioned on state alone (D2;
  `docs/guidance/engineering/concurrency-tests.md`).
  Done. The three transitions take `observed` (`LeaseObservation`) and refuse on any
  difference before any write, guard call or report; the port's wrappers and both
  protocols carry it. Library integration (`test_lease_due_claim.py`, one ledger through
  `LedgerSiteAuthority`, with the eventing recorder and a recording release guard), on
  each transition: activation first refuses the claim with nothing recorded; the claim
  first refuses activation and leaves one lapse report; a truncation between read and
  claim refuses it; no observed values proceeds on state alone; an activation arriving
  during a paused claim waits and is refused — passed.
- [x] 3.3 A failure that takes a reservation out of `leased` with an end context first
  records, in the same transaction, the lease-end report the context names under the
  transition key a release and `begin_releasing` use, then its own `release_failure`
  report. Verify with library-integration tests in
  `kit/site/tests/integration/test_ledger_events.py`: "A release fails directly at the
  activation deadline", the same pair for a lease claimed at its end, and a repeated
  failure creating no further event (D5; `site-capacity`'s "Every ending transition
  records one event").
  Done. From `leased` with an end context, `record_release_failed` records the context's
  report under key `end`, then its `release_failure` report: cause always
  `release_failed`, the context's claimed deadline and phase. Library integration
  (`test_ledger_events.py`: the pair for a lapse and for a lease end; a repeated failure
  refused; a failure after `begin_releasing` recording only its own; a failing recorder
  rolling both back) — passed; `test-before` failed the first three at `a3febb9dd`.
- [x] 3.4 Verification point: `make -C kit/site test` passes (library integration). End-to-end:
  none until section 4 has the lifecycle pass the observed values; the lapse itself is
  section 8's scenario.
  Done: `kit/site` 478 and `make test-compute-provisioning` 629 passed;
  `change-workflow run pre-commit` passed.

## 4. The provisioning service acts on the deadline and projects it

Delivers the lifecycle passing the due read's values and building the lapse's end context,
the compute lease view's deadline, and the projected pool's resolved deadline (D2, D5,
D6's projection; `physical-provisioning`'s "The lease watchdog releases a lease the site
reports due" and "An activation lapse is reported as an intended lease end";
`compute-provisioning-contract`'s "A lease view shows the lease's activation deadline";
`site-capacity`'s "Resource-pool projection metadata"). Touches `provisioning/compute`,
its contracts and service, and `kit/site`'s projection allowlist.

- [x] 4.1 The lease lifecycle passes the due read's observed values on the first move of a
  due lease through each of the three wrappers, leaves a refused lease untouched for a
  later cycle, and builds the end context from what made the lease due: cause
  `activation_lapsed`, the deadline as `claimed_deadline` and phase `activation` for the
  deadline; `expiry`/`lease` for the end, the end winning a tie; `_mark_release_failed`
  keeps the phase under cause `release_failed`
  (`provisioning/compute/src/compute_provisioning/lease_lifecycle.py`). Verify by
  extending `provisioning/compute/tests/integration/test_release.py` (library integration)
  with "A storefront stops before delivery", "A storefront stops after activation", "A
  create is in flight at the deadline", "Activation lands between the due read and the
  release", "The watchdog claims an activation lapse", "The release fails at the claim",
  "Deadline and end coincide" and "No report has reached the storefront".
  Done. `_run_cycle` builds a `LeaseObservation` and the end context
  (`_due_end_context`: `activation_lapsed`/`activation`, the deadline as claimed deadline
  and effective instant, where an unactivated lease's deadline came strictly before its
  end; `expiry`/`lease` otherwise) and passes the observation on every transition of a due
  lease's first move, the submit-error path included; `_mark_release_failed` passes the
  context unmodified. Library integration (`test_release.py`, the lifecycle over the real
  ledger, release executor and status port, with injected time): every listed scenario —
  a create in flight claimed into `releasing` with capacity held until teardown is proven;
  a late activation leaving nothing written on the direct, teardown and unreleasable paths
  — passed. Unit (`test_lease_lifecycle.py`, the context for each case) — passed.
- [x] 4.2 The compute contract's lease view gains the optional `activation_deadline_utc`
  (`provisioning/compute/contracts/src/compute_provisioning_contracts/contracts.py`), filled
  from the reservation (`provisioning/compute/src/compute_provisioning/leases.py`), never
  defaulted. Verify with a contracts unit test that a reader of the current major reads a
  view without it, and a lease-route test in the provisioning service that both a lease with
  a deadline and one without read correctly ("A lease with a deadline is read", "A lease
  with no deadline is read").
  Done: `LeaseView.activation_deadline_utc`, optional, filled by `lease_view` without a
  default. Unit (contracts) and application integration (`test_leases_api.py`: 900 seconds
  read through the seller's get and the operator's list; a null column reads none) —
  passed.
- [x] 4.3 The provisioning service writes `delivery_deadline_seconds` into each pool's
  projected metadata from the resolver section 1 exports, omitted where the pool resolves
  none
  (`provisioning/compute/service/src/compute_provisioning_service/services/capacity_inventory.py`,
  `load_capacity_pool_metadata`), and `_POOL_METADATA_FIELDS` in
  `kit/site/src/market_site/projections.py` allows it. Verify with a `kit/site` projection
  test that the field passes the allowlist and a change advances the revision and digest,
  and a provisioning-service test for "A pool's resolved delivery deadline is projected" and
  "A pool resolving none projects no deadline".
  Done. `load_capacity_pool_metadata` takes the providers' defaults and writes each pool's
  value through `resolve_delivery_deadline`, omitted when none; `_POOL_METADATA_FIELDS`
  allows it; `validate_resource_pool_projection` checks a present value is positive
  seconds; `kit/site-client`'s `build_resource_pool_row` takes it. Unit (`kit/site`'s
  `test_projections.py`, the service's `test_capacity_inventory.py`, the site-client
  fixture tests) and application integration (`test_capacity_api.py`: a VM pool stating
  nothing projects 1800 and one stating `none` no key; a commit one second above the
  projected value refused 409, one at it recorded) — passed. The service's integration
  conftest composes its own ledger's reader with the container's defaults, so a fact the
  container's reader gains is added there too.
- [x] 4.4 Verification point: `make test-compute-provisioning-contracts`, `make
  test-compute-provisioning`, `make -C provisioning/compute/service test` and `make -C
  kit/site test` pass (library integration, application integration of the lease routes).
  End-to-end: the lane deals of section 2's list, now under a watchdog that reads deadlines;
  `e2e_compute_dynamic_listings` and `e2e_listing_shapes` read the projection the field
  joins. Their passing shows no delivered lease is reclaimed and the projection still
  publishes.
  Done: `make test-compute-provisioning-contracts` 196, `make test-compute-provisioning`
  643, the provisioning service 729 unit and 707 integration, `kit/site` 479 and
  `kit/site-client` 74 passed; `change-workflow run pre-commit` passed. End-to-end:
  validation's pipeline run; no lane deal leaves an unactivated lease past its deadline
  while the watchdog runs (8.2).
  Fix (26 F2): the API-credit host's `load_pool_directory`
  (`domains/apicredits/service/src/apicredits_service/db/database.py`) projects each pool's
  resolved deadline, with no provider default. Library integration (`test_default_pool.py`,
  `test_the_projection_carries_the_deadline_a_pool_resolves`) — passed, the service 150;
  `test-before` failed it at `c545a2ee7`.

## 5. The storefront commits the accepted deadline and classifies the lapse

Delivers the delivery path sending the accepted deadline, its handling of the ceiling's
409, the clock-double properties of the two anchors, and the classification of the lapse
report (D1, D5, D6's commit; `compute-delivery`'s "Delivery commits the Agreement window";
`deal-lifecycle`'s "A site's activation-lapse report is classified by its cause and its
phase"). Touches `domains/compute/delivery`, `kit/capacity-publication` and
`domains/compute`.

- [x] 5.1 The delivery path's commit step sends the delivery record's accepted
  `delivery_deadline_seconds`, omitted where it holds none and never a commitment instant,
  through `CapacityEffects.commit`
  (`kit/capacity-publication/src/market_capacity_publication/capacity.py`, and
  `capacity_remote.py`) and the site client
  (`domains/compute/delivery/src/compute_delivery/path.py`). Verify by extending
  `domains/compute/delivery/tests/integration/test_drive_commit.py` (library integration):
  "A deal accepted a delivery deadline" on the first attempt and every retry, "A deal
  accepted no delivery deadline", and a commit the site refuses for exceeding its pool
  answering 409 and being recorded as seller failure before dispatch with the reservation
  released through the no-dispatch path.
  Done. `_site_commit` sends `deal.record.delivery_deadline_seconds` through
  `CapacityEffects.commit`, `core_storefront.aggregation.AggregateCapacityClient.commit` and
  the `SiteCapacityAuthority` protocol to the site client (`capacity_remote.py` holds no
  commit). Library integration (`test_drive_commit.py`, over the real servicing journal and
  a fake site recording each commit's deadline): 1800 seconds on the first attempt and on
  the retry, with no commitment instant; none for a deal accepting none; a 409 ended as
  `start_failure` under `delivery:commit-refused:res-1`, a terminate intent journaled, the
  reservation released and nothing dispatched — passed. Unit (`kit/capacity-publication`'s
  `test_capacity.py`, `core/storefront`'s `test_aggregation.py`) — passed.
- [x] 5.2 Under clock doubles in the delivery path's integration suite, prove "The site's
  deadline follows the deal's when the start has passed" (the site's deadline after the
  record's in real time whatever the clocks' offset, ahead or behind) and "A future start
  bounds the site's deadline by the clocks' offset" (no more than the offset before), with
  the site served by its library composition (D1's Why; design review 15, F2).
  Done (`domains/compute/delivery/tests/integration/test_commit_clocks.py`, library
  integration): the path commits through the production `AggregateCapacityClient` and
  `SiteCapacityClient` over `ASGITransport` to `kit/site`'s capacity router over a real
  migrated ledger under the admission core, the site's time source offset from the
  storefront's by -3600, -300, 0, 60 and 300 seconds. Start passed (approval 600 s after
  the start, commit 300 s later): the site's deadline falls after the delivery record's for
  every offset. Future start: the record's deadline less the site's equals the offset —
  passed. The compute-delivery `dev` group gains `arkhai-kit-site` and the distributions
  the test imports.
- [x] 5.3 `classify_site_end` (`domains/compute/src/arkhai_compute/end_classification.py`)
  reads phase `activation` as an activation lapse only under cause `activation_lapsed`, and
  an `activation` report under `release_failed` as an echo of the end already classified.
  Verify with unit tests in `domains/compute` for "The site reclaims a lease the storefront
  never delivered", "A teardown fails after a lapse" and "A release fails at the site's
  claim", and the echo, pending and seller-failure branches D5 lists.
  Done. `_activation_end` classifies a phase `activation` report by its cause. Under
  `activation_lapsed` it echoes the storefront's recorded `delivery_deadline` end, whatever
  the order of their instants, or an earlier lawful end; it waits while the deal's own
  deadline passed before the report's instant unrecorded, or while a payment observation
  is awaited; otherwise it is `activation_lapse`. Under `release_failed` it echoes the
  `lease_ended` end classified at the same instant, waiting until there is one; any other
  cause is pending. `classify_site_end` and `site_classification` take the classified
  ends (`ClassifiedEnd`), the deal's `deadline` and `payment_unobserved`, which
  `kit/deal-servicing`'s journal exports and its deadline barrier calls. A lapse at the
  deal's own deadline is the seller's (design, "Implementation notes"). Unit
  (`test_end_classification.py`, 41) and library integration (`test_deadline_barrier.py`)
  — passed; `test-before` failed the classifier at `a3febb9dd`. Application integration
  (the VM storefront's `test_lifecycle_failures.py`,
  `test_a_lapse_at_the_deals_own_deadline_is_its_one_end_and_is_filed_once`) — passed.
- [x] 5.4 Verification point: `make -C domains/compute/delivery test`, `make -C
  kit/capacity-publication test` and `make -C domains/compute test` pass (unit, library
  integration). End-to-end: `e2e_vm_payment_deal`, `e2e_vm_payment_purchase`,
  `e2e_vm_recurring_purchase`, `e2e_bare_metal_payment_deal` and
  `e2e_bare_metal_recurring_purchase` commit the accepted deadline (the lanes' clauses state
  300 seconds, below every default); section 8's scenario covers the lapse's
  classification.
  Done: `domains/compute/delivery` 147, `kit/capacity-publication` 138, `domains/compute`
  40, `kit/deal-servicing` 150 and `core/storefront` 255 passed; `change-workflow run
  pre-commit` passed. End-to-end: validation's pipeline run.
  Fix (26 F1, the owner's decision A, under D5): the journal admits the storefront's own
  missed deadline as a controlling end later than the report it controls
  (`_validate_controlling`), `selected_end` is the earliest request naming no controlling
  end, and the compute delivery path's end hand-off uses it; the deal-lifecycle delta
  modifies "End service keeps the earliest final request" and "The recorded end retains
  cause and source".
  Fix (26 F3): library integration (`kit/deal-servicing`'s `test_echo_selection.py`: the
  skewed echo admitted with one end and one filing; a report earlier than another
  controlling end refused; a release failure's pair one end, the lapse; 154 passed) and
  application integration (the VM `test_lifecycle_failures.py`: a recurring deal's lapse
  pending until a deal-servicing cycle records the payment observation, then
  `activation_lapse` with one filing, and a direct release failure with its lapse one end;
  the bare-metal `test_lifecycle_ends.py`, the pair through the app's route) — passed (VM
  725 integration and 1173 unit, bare metal 768); `test-before` at `c545a2ee7` failed the
  skewed echo and both pairs.
  Fix (28 O1): each of the delivery wheel's eight `dev` dependencies carries a comment
  naming its use in `test_commit_clocks.py`; the diagram is 9.9's.
  The round's fixes passed `change-workflow run pre-commit` (`make test`, 610 s).

## 6. Publication caps the clause's deadline at the pool's, on both paths

Delivers one shared publication rule, its capped-value report, and the once path's
single-option refusal (D7; `storefront-publication`'s "A compute option's delivery deadline
is its clause's, capped at its pool's"; `deal-lifecycle`'s "The delivery deadline is the
availability term the clause sets within the site's ceiling" and "Lifecycle terms are part
of the selected option"). Touches `kit/settlement-runtime`, `kit/arkhai-payments`,
`kit/deal-lifecycle` and `kit/capacity-publication`.

- [x] 6.1 Add the shared function that, given the clause's configured deadline and the pool
  port's value, returns the published value — the clause's, capped at the pool's; the
  pool's where the clause states none; none with neither — and, where it lowered a clause's,
  a `diagnose` report with reason `delivery_deadline_capped_by_pool` naming the site, pool,
  mechanism, configured and published values. Run it in
  `kit/settlement-runtime/src/market_settlement_runtime/rate_publication.py` on both the
  recurring and the once path, and have the payments builder
  (`kit/arkhai-payments/src/market_arkhai_payments/settlement_config.py`) receive the
  resolved value instead of choosing between clause and pool. Verify with unit tests over
  the decision table in D7 and the scenarios "A clause states a deadline and the pool port
  gives none", "The pool's value is above the clause's", "The pool port gives a deadline"
  and "The clause states no deadline".
  Done. `published_delivery_deadline(configured, pool)` in `rate_publication.py` is the
  rule; `PoolDeliveryDeadline(seconds, capped)` applies it through `cap(configured)`.
  `ClausePublication.publish` builds one per clause (the pool's value only for a compute
  composition) and reports a lowered clause through `diagnose`
  (`delivery_deadline_capped_by_pool`, the mechanism, `configured_seconds`,
  `published_seconds`; the storefronts' recorders add the site and pool). The recurring
  path passes it to `derive_rate_preset` as `pool_deadline`; the once path hands it to the
  payments builder as the `pool_delivery_deadline` resource, through which the builder
  resolves its clause's deadline (design, "Implementation notes"). Unit
  (`test_rate_publication.py`, the D7 table and each scenario; `kit/arkhai-payments`'s
  `test_settlement_config.py`) and storefront integration (the VM `test_publication_loop.py`:
  a 900-second pool under 1200-second clauses publishes 900 on all three payment options,
  with three reports) — passed.
  Limit: on the paths that only log a diagnostic (the VM stored-listing rebuild,
  `derive_listing` with no recorder) the cap's detail names neither site nor pool.
- [x] 6.2 The once path refuses an option whose dispute window cannot cover the published
  deadline plus the authority's minimum as one clause, with
  `dispute_window_before_delivery_deadline` through `diagnose`, instead of raising out of
  `validate_terms` (`kit/deal-lifecycle`'s `terms.py`) into a `payload_unbuildable` refusal
  of the whole candidate (`kit/capacity-publication/src/market_capacity_publication/cycle.py`).
  Verify with a library-integration test that the candidate's other mechanisms' options
  still publish and the cycle's `PublicationCycleReport` records the refusal ("A once-only
  option's window cannot cover the pool's deadline"; "The dispute window ends before the
  deadline can be filed on" on both paths).
  Done. `validate_terms` raises `DisputeWindowBeforeDeadline`, a `ValueError` keeping its
  message, for a compute option whose window is short of its deadline plus the authority's
  minimum; `ClausePublication.publish` reports it as
  `dispute_window_before_delivery_deadline` (`DISPUTE_WINDOW_BEFORE_DELIVERY_DEADLINE`, now
  shared) and omits that clause alone; `cycle.py` needed no change. Unit (`kit/deal-lifecycle`'s
  `test_terms.py`, `kit/settlement-runtime`, `kit/arkhai-payments`) and storefront
  integration (the VM `test_publication_loop.py`, a 3000-second pool: the once and
  on-demand options omitted with the reason, Alkahest and spot published, nothing
  `payload_unbuildable`) — passed.
  Limit: a compute once option with no deadline whose window is short of the authority's
  minimum alone still raises a plain refusal, so its whole candidate is
  `payload_unbuildable`; D7 asks only for the deadline case.
- [x] 6.3 Verification point: `make -C kit/settlement-runtime test`, `make -C
  kit/arkhai-payments test`, `make -C kit/deal-lifecycle test` and `make -C
  kit/capacity-publication test` pass (unit, library integration). End-to-end: none
  until section 7 supplies the port; the lanes' publications are its evidence.
  Done: `kit/settlement-runtime` 320, `kit/arkhai-payments` 363 and `kit/deal-lifecycle` 89
  passed; `kit/capacity-publication` and both storefronts passed in `change-workflow run
  pre-commit`'s `make test`. Its first run failed
  `test_negotiate_controller.py::test_an_exact_retry_is_answered_from_the_recorded_round`,
  which passed three times alone and on the next full run: recorded as intermittent, not
  investigated.

## 7. Both compute storefronts supply the pool's projected deadline

Delivers the projection's reader with its three results, each listing source carrying the
pool's value onto its candidates, both compositions supplying `delivery_deadline_for_pool`,
and a pool with an unreadable value held (D6, D7; `storefront-publication`'s requirement as
in section 6). Touches `kit/resource-pools-contracts` and the VM and bare-metal storefronts.

- [x] 7.1 Add the reader of a projected pool's `delivery_deadline_seconds` beside the
  declaration readers
  (`kit/resource-pools-contracts/src/market_resource_pools_contracts/site_declarations.py`),
  returning a value, absence, or unreadable for zero, a negative, a string, a boolean or any
  other kind. Verify with unit tests over each form (D6; design review 15, F3).
  Done. `projected_delivery_deadline(pool)` in `site_declarations.py` returns the seconds,
  or `None` when the key is absent, and raises `UnreadableDeliveryDeadline` for anything
  else present; `read_site_declarations` marks such a pool unresolvable with
  `pool_delivery_deadline_unreadable`. Unit (`test_site_declarations.py`, every form, under a
  current and an older producer) — passed.
- [x] 7.2 The VM listing source carries the read value on each candidate's resources as it
  carries `max_duration_seconds`
  (`domains/vms/storefront/src/market_storefront/services/listing_service.py`), and the bare-metal
  storefront carries it on its candidate
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/settlement_composition.py`
  and its publication composition); each composition supplies `delivery_deadline_for_pool`
  returning it, through the shared function of section 6. An unreadable value makes the pool
  unresolvable as an unreadable declaration does: its listing held as last derived and the
  problem reported through `diagnose`, the site's other pools publishing. Verify with each
  storefront's integration suite: a pool resolving 900 against a clause of 1200 publishes
  900 with the report, a pool resolving none publishes the clause's value, and "The
  projected deadline cannot be read" holds one pool and publishes the other, never
  publishing an uncapped clause value; and an application-integration case per storefront
  that a published listing's option carries the capped value.
  Done, by a different route from the plan's (design, "Implementation notes"):
  `kit/capacity-publication`'s `SiteProjectionState.pool_delivery_deadline(site_id,
  pool_id)` reads the site's held generation through `projected_delivery_deadline` (`None`
  for a pool it does not carry or no pool id, `CapacityBindingError` for a site holding no
  generation, the reader's refusal for an unreadable value), and each storefront's runtime
  wires `delivery_deadline_for_pool` to it (the VM `server.py` through
  `build_vm_settlement_composition`, the bare-metal `runtime.py` through `from_raw_config`);
  the port's signature is unchanged. Unit (`test_site_projection_state.py`; the bare-metal
  `test_app_composition.py`) and storefront integration (the VM `test_publication_loop.py`,
  the bare-metal `test_http_publication_rates.py`, listings read through the app's typed
  client: 900 published under 1200 with three reports; a pool projecting none publishes
  1200; a pool projecting `"1800"` held with `pool_delivery_deadline_unreadable` beside one
  publishing 900) — passed.
  Limits: the VM `server.py` wiring is exercised by no test, and no lane can show either
  wiring, since the lanes' pools project more than their clauses' 300; a VM listing
  created naming only a resource carries no pool id, so it publishes its clause's
  deadline uncapped, though the site enforces the pool's at commit; a value made
  unreadable between the poll that cleared the pool and the option's derivation refuses
  that candidate as `payload_unbuildable` for one cycle.
- [x] 7.3 Verification point: `make -C kit/resource-pools-contracts test`, `make -C
  domains/vms/storefront test` and `make -C domains/bare_metal/storefront test` pass (unit,
  library integration, application integration). End-to-end: `e2e_vm_payment_purchase`,
  `e2e_vm_recurring_purchase`, `e2e_bare_metal_payment_deal` and
  `e2e_bare_metal_recurring_purchase`, whose drivers assert the published deadline equals
  the lanes' 300 seconds, which D7 publishes as the clause's value under each pool's
  default; `e2e_compute_dynamic_listings`, `e2e_listing_shapes` and
  `e2e_bare_metal_publication` publish under the port.
  Done: `kit/resource-pools-contracts` 576 and `kit/capacity-publication` 139 passed; both
  storefronts passed in `change-workflow run pre-commit`'s `make test`. End-to-end:
  validation's pipeline run; the lanes' pools project 1800 and 7200, above their clauses'
  300, which publish uncapped.

## 8. The bare-metal commitment instant, the lane's activation lapse, and the handbook

Delivers the bare-metal storefront's commitment instant from its time source, one VM lane
scenario of the change's premise end to end, and the operator handbook's upgrade note,
clock bound and rewritten procedure (D9, D1, D2, D5, D8; `physical-provisioning`'s "The
lease watchdog releases a lease the site reports due"). Touches the bare-metal storefront,
`e2e-tests` and `docs/operator-handbook.md`.

- [x] 8.1 Replace the `SELECT unixepoch()` read in
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/sqlite_client.py` with the
  process's time source. Verify with a bare-metal storefront test under injected time that a
  deal not paid through payments confirms its commitment at the injected instant (D9;
  `docs/guidance/engineering/implementation.md`, "One time source per process").
  Done: `save_bare_metal_settlement_evidence` takes the commitment instant of a deal not
  paid through payments, with none recorded, from `injected_time.now()`. Application
  integration (`test_http_settlement.py`,
  `test_a_deal_not_paid_through_payments_commits_at_the_process_instant`, under an injected
  source two minutes behind the wall clock) — passed; `test-before` failed it at
  `a3febb9dd`. The storefront's `updated_at` stamps in `sqlite_client.py` still read
  SQLite's `'now'`: an unowned gap in `openspec/changes/README.md`.
- [x] 8.2 Add the VM lane scenario `e2e_vm_activation_lapse`
  (`e2e-tests/tests/e2e/roles/scenarios/vms/`), registered in `e2e-tests/pyproject.toml` and
  in the VM lane's `E2E_MODULE` in `e2e-tests/Makefile` with its ordering note: a deal
  bought and committed with the storefront's loops held before delivery, lane time set past
  its activation deadline, the lease watchdog stepped, the site reclaiming the lease with an
  `activation_lapsed` report, and the report reaching the storefront and being classified
  once its loops resume; capacity returned only after proven release. Verify with `make -C
  e2e-tests` unit tests for any helper it adds and a local run of the VM lane's scenario
  (`docs/development/VALIDATION_RUNBOOK.md`; `docs/guidance/repository/deal-scenarios.md`).
  Confirm no other VM or bare-metal lane scenario leaves an unactivated lease past a
  deadline with the watchdog running.
  Done: `e2e-tests/tests/e2e/roles/scenarios/vms/test_vm_activation_lapse.py`, with its own
  resource, host and pool (`E2E_ACTIVATION_LAPSE_HOST`, `E2E_ACTIVATION_LAPSE_POOL_ID` in
  `host_registry.py`), its marker, and its place and ordering note in the VM lane's
  `E2E_MODULE`. A hosted `arkhai.payments.v1` deal whose Agreement starts a minute later is
  committed with nothing dispatched. Stages: 01 the published and committed 300 seconds,
  and the lease view's `activation_deadline_utc` the start plus 300, unactivated; 02 a
  second short of the deadline, one watchdog cycle changes nothing; 03 at the deadline one
  cycle releases the lease with one verified report (`activation_lapsed`, phase
  `activation`, claimed deadline and effective instant the deadline); 04 after one
  event-delivery cycle, one `capacity_released` stage event, and the buyer's read of the
  kept report, the end the lapse at the deadline, progress `released`, one filing
  `pending`; 05 past the deadline a deal-servicing step leaves the end and shows the filing
  `accepted`, a second step changing nothing. Stages 02, 03 and 05 skip off injected lane
  time. The report is classified on receipt (design, "Implementation notes"). Unit (`make
  -C e2e-tests test-unit`, 1342) and the VM lane's module locally (5 passed) — passed.
  Every other VM and bare-metal lane module activates its leases before lane time passes
  their deadline. `e2e-tests/README.md` and `TESTING.md`'s VM lane name the scenario.
- [x] 8.3 In `docs/operator-handbook.md`: rewrite "Leases the storefront has not delivered"
  (the site reclaims a lease with a recorded deadline; the manual procedure remains for a
  lease with none); state the tag in "Pool definitions" (a number, nothing, `none`; the
  providers' defaults); and add an upgrade note under "Upgrading a deployment" for the
  release that carries this change: existing leases carry no deadline, pools that state
  nothing take their provider's default, a deal accepted above it is refused at commit, and
  the site's clock and the storefront's are kept synchronised within a stated bound, which
  can be no looser than the signed hop's skew every exchange between them already requires
  (300 s by default), a delivery within that bound of the deadline on a lease whose start
  follows its commit being the seller's risk (D1, D3, D8). Verify the handbook's commands
  and keys against the code (`make check-doc-citations
  CHANGE=enforce-delivery-deadlines-at-the-site`).
  Done. "Pool definitions" states the tag (a number or `none`; nothing taking `vm.ansible`
  1800, `bare_metal.ansible` 7200, or none), what the resolved value bounds,
  `invalid_delivery_deadline`, and that a recorded deadline does not move. "Leases the
  storefront has not delivered" states the site's reclaim, the `activation_lapsed` report,
  an earlier activation winning, the clock bound (the signing skew, 300 seconds by default)
  and the manual procedure for a lease with a null `activation_deadline_utc`. The upgrade
  note is a bullet of "What the upgrade from v0.3.0 changes". Keys and values checked
  against the code; `make check-doc-citations
  CHANGE=enforce-delivery-deadlines-at-the-site` passed.
- [x] 8.4 Verification point: `make -C domains/bare_metal/storefront test`, `make -C
  e2e-tests test`, the VM lane's `e2e_vm_activation_lapse` run locally, and the citation
  check pass. End-to-end: `e2e_vm_activation_lapse` (added), and the full VM and
  bare-metal lanes, which every earlier section's behaviour runs under.
  Done: the bare-metal storefront 766, `e2e-tests` unit 1342, `domains/compute` 41 and the
  VM storefront 722 passed, `e2e_vm_activation_lapse` locally 5 passed, and the citation
  check passed; `change-workflow run pre-commit` passed. End-to-end: validation's pipeline
  run of the full VM and bare-metal lanes.
  Fix (27 V1): both storefronts acknowledge a lease-end report of a reservation outside
  their deals with `{"status": "no_deal"}` and record nothing
  (`domains/vms/storefront/src/market_storefront/controllers/lease_reports.py`; the
  bare-metal `api.py`, `lease_ended`, which first checks the path's reservation and the
  reporting site's peer), so the site's consumer no longer parks a storefront after an
  administrator's release; the deal-lifecycle delta adds the requirement, and the scenario
  runs one event-delivery cycle (`run_event_delivery_cycle`) before stage 04. Application
  integration (both storefronts' `test_lifecycle_ends.py`, another site's report refused
  403) — passed; `test-before` at `c545a2ee7` failed both on the 404.

## 8a. The version bumps, pins and floors the change owes

Added on closeout's return (9.7's note): delivers the package versions the change's edits
owe against `marketplace-v0.4.0`'s release record, which no check caught, and the
dependency bounds that follow from them (repository obligation:
`docs/guidance/repository/package-versions.md`, "Before 1.0.0" and "Compatibility is
owed to what a release has shipped"; `docs/guidance/engineering/versioning.md`, "One bump
per unit of work" and "Before 1.0.0"). Touches `pyproject.toml` files and their locks
only; no code changes.

- [x] 8a.1 Bump `arkhai-compute` (`domains/compute/pyproject.toml`) from 0.3.0 to 0.4.0,
  the minor step its incompatible `end_classification.py` edits owe (`classify_site_end`
  and `site_classification` gained required arguments; `ClassifiedEnd` added). Raise the
  floor of the two consumers that rely on the new classification,
  `domains/vms/storefront/pyproject.toml` and `domains/bare_metal/storefront/pyproject.toml`,
  from `arkhai-compute>=0.3.0` to `>=0.4.0`. Verify `make check-version-bumps` passes (one
  step from the merge base).
  Done as planned; the buyers' and domains' floors stay, calling none of the changed
  classification. `make check-version-bumps` passed.
- [x] 8a.2 Bump `arkhai-kit-settlement-runtime` (`kit/settlement-runtime/pyproject.toml`)
  from 0.8.2 to 0.9.0, the minor step its incompatible edit owes (`derive_rate_preset`'s
  deadline argument replaced by `pool_deadline: PoolDeliveryDeadline`;
  `PoolDeliveryDeadline` and `published_delivery_deadline` added). Move the exact pins
  `arkhai-kit-settlement-runtime==0.8.2` to `==0.9.0` in `kit/arkhai-payments`,
  `core/buyer`, `kit/config`, `kit/contact-exchange`, `domains/vms/buyer` and
  `domains/bare_metal/buyer`, and raise the two storefronts' floors
  (`domains/vms/storefront`, `domains/bare_metal/storefront`) from `>=0.8.0` to `>=0.9.0`,
  since they publish through the cap that version introduces. Verify `make
  check-version-bumps` passes.
  Done as planned. The other packages whose pins or floors moved were already bumped on
  `dev` past `marketplace-v0.4.0` (`arkhai-core-buyer` 0.9.0, `arkhai-kit-config` 0.6.2,
  `arkhai-kit-contact-exchange` 0.6.0, `arkhai-vms-buyer` 0.14.0, `arkhai-bare-metal-buyer`
  0.10.0, both storefronts 0.31.0, `arkhai-compute-delivery` 0.3.0), so they need no bump
  of their own; the runtime's other floors stay, none calling `derive_rate_preset` or the
  cap. `make check-version-bumps` passed.
- [x] 8a.3 Raise `arkhai-compute-delivery`'s floor on `arkhai-kit-deal-servicing`
  (`domains/compute/delivery/pyproject.toml`) from `>=0.4.0` to `>=0.5.0`, the version whose
  end selection excludes echoes, which the delivery path relies on.
  Done as planned, its comment naming that reliance.
- [x] 8a.4 Relock every project whose declarations changed or that resolves a bumped
  package (`make lock`, narrowed with `PROJECTS` where that suffices), so each lock holds
  the bumped wheels.
  Done with `make lock` unnarrowed: 35 locks changed, each only in the bumped versions,
  wheel paths and moved specifiers (`arkhai-kit-settlement-runtime` 0.9.0 in 33,
  `arkhai-kit-arkhai-payments` 0.10.0 in 16, `arkhai-compute` 0.4.0 in 12).
- [x] 8a.5 Verification point: `make check-version-bumps`, `make check-packaging` (locks,
  environments, layers, scope, dependencies, kinds, release declaration) and `make
  check-release-versions` pass; the suites of every package whose declarations changed pass
  (`make -C domains/compute test`, `make -C kit/settlement-runtime test`, both storefronts',
  both buyers', `make -C domains/compute/delivery test`, and `kit/arkhai-payments`',
  `core/buyer`'s, `kit/config`'s and `kit/contact-exchange`'s); and `change-workflow run
  pre-commit enforce-delivery-deadlines-at-the-site` passes. End-to-end: none adds coverage;
  every VM, bare-metal and API-credits lane scenario installs the relocked wheels, so the
  full lanes the next validation gathers are its evidence.
  Done: `make check-version-bumps`, `make check-packaging` and `make
  check-release-versions` passed; `change-workflow run pre-commit`'s `make test` passed
  whole (`domains/compute` 41, `kit/settlement-runtime` 320, the VM storefront 1173 and 725,
  the bare-metal storefront 768, the VM buyer 349, the bare-metal buyer 88,
  `domains/compute/delivery` 147, `kit/arkhai-payments` 363, `core/buyer` 182, `kit/config`
  273, `kit/contact-exchange` 146, `kit/resource-pools` 147). No code changed, so these show
  the relocked environments resolve and run. End-to-end: the next validation's full lanes
  run the relocked wheels.

Outside the plan (section 8a's fresh-context check, each confirmed against the code):
- `arkhai-kit-arkhai-payments` 0.9.1 to 0.10.0: the change edited its public
  `arkhai_payments_option_builder` incompatibly (it caps the clause's deadline at a typed
  `resources["pool_delivery_deadline"]` rather than publishing
  `resources["delivery_deadline_seconds"]`), and `dev` had bumped it only a patch step from
  the released 0.9.0. Its pins move to `==0.10.0` (`domains/bare_metal/storefront`,
  `domains/bare_metal/buyer`) and `domains/vms/storefront`'s floor to `>=0.10.0`; its other
  consumers' floors stay, none reaching the builder's deadline (the API-credits storefront
  passes neither `compute` nor `pool_delivery_deadline`).
- `kit/settlement-runtime`'s floor on `arkhai-kit-deal-lifecycle` rises to `>=0.6.0`
  (`DisputeWindowBeforeDeadline`), and `kit/resource-pools`' on
  `arkhai-kit-resource-pools-contracts` to `>=0.5.0` (`NO_DELIVERY_DEADLINE`,
  `stated_delivery_deadline`); a scan of every touched package's floors found no other.
- `make check-version-bumps` passed after these.

The change's final versions: `arkhai-compute` 0.4.0, `arkhai-kit-settlement-runtime`
0.9.0, `arkhai-kit-arkhai-payments` 0.10.0, with the pins and floors above.

Implementation round fix (triage of review 44, F1; the owner chose the fix over deferral),
concerning no section of the plan
([`integration-tests.md`, "No raw calls: the typed client is the contract"](../../../../docs/guidance/engineering/integration-tests.md#no-raw-calls-the-typed-client-is-the-contract)):
- `report_lease_ended(capacity_reservation_id, report, *, request_id, origin)` on both
  `StorefrontClient` and `SyncStorefrontClient` (`core/storefront-client`), modelled on
  `notify_capacity_released`: it owns the route, the `lease_ended` operation and resource,
  and sends the signed report's JSON object as given; the README's `service` role line
  names the callback. The provisioning service's `LeaseEndReportDestination` and its
  runnable lease-end example send through it, and every happy-path call to the callback in
  both storefronts' integration tests uses it. The `admin`-signed rejection rows of both
  `test_administrator_reach.py` files, `docs/attachments/vm-site-report/first_use.py` and
  the bare-metal `examples/lifecycle_first_use.py` stay raw.
- No version moves: `arkhai-core-storefront-client` 0.31.0 is already a minor step past
  the released 0.30.0, and the service's pin and the storefronts' floors name it
  ([`versioning.md`, "One bump per unit of work"](../../../../docs/guidance/engineering/versioning.md#one-bump-per-unit-of-work)).
- `.agents/workflow.toml`'s `[workflow] version` widens to `">=0.2, <0.3"` on the owner's
  word, the edit made by the orchestrating session; two citations of
  `market_storefront/listing_service.py` now cite `market_storefront/services/`.

Evidence: unit (`core/storefront-client`, 120, with
`test_lease_end_report_sync_async_contract_sends_the_report_as_signed`, which `test-before`
failed at `bf4f58f42`); application integration (the VM `test_lifecycle_ends.py` 5; the
bare-metal `test_lifecycle_ends.py`, `test_lifecycle_dispatch.py` and
`test_double_dispatch.py` 29; the provisioning service's `test_lease_end_reports.py` and
`test_double_dispatch.py` 53); `make first-use-lease-end` printed every property true;
`change-workflow run pre-commit enforce-delivery-deadlines-at-the-site` passed.

## 9. Closeout

Order note (closeout, 2026-12-01): 9.7's checks ran before 9.3–9.6 so that a return to
implementation would come before closeout wrote any permanent document. 9.7 found
version bumps owed (its note), and the change returned to implementation with 9.3–9.12
open. Closeout resumed 2026-12-02 at `6adbb3abe` (section 8a and review 44's fix since):
9.1, 9.2 and 9.7 were run again on that tree, then 9.3–9.12 in order.

- [x] 9.1 Comment hygiene: run `make check-comment-hygiene`; any finding, or a comment the
  change added that names the change, a task or a review, returns the change to
  implementation.
  Done: `make check-comment-hygiene` passed (no change ids, task numbers or change names
  outside `openspec/`). The comments and docstrings the change added
  (`git diff origin/dev...HEAD`) were read for history wording and for references to a
  review, migration or change: none. A comment on a lease "committed before the site
  recorded deadlines" describes rows a 0.4.0 database holds; "now" in
  `test_vm_activation_lapse.py`'s stage 05 docstring is the scenario's own sequence.
  Again on `6adbb3abe` (2026-12-02): `change-workflow check change-names` and `check
  task-references` reported nothing, `make check-comment-hygiene` passed, and the comments
  section 8a and review 44's fix added (the `report_lease_ended` docstrings, the transport
  test's docstring, the delivery wheel's floor comment) describe the current system.
- [x] 9.2 Import placement: check the imports the change added against the engineering
  guidance's "Imports go at module level"; one that should move returns the change to
  implementation.
  Done: the change adds no import below module level. The added Python lines hold no
  indented `import` or `from … import`; the same on `6adbb3abe`.
- [x] 9.3 Documentation compliance: re-check D1–D9 against `openspec/README.md`,
  "Documentation placement", and `AGENTS.md`'s placement table, and confirm each permanent
  document written describes the current state with no wording relative to the change.
  Done. Each decision's description goes to its capability's companion and its rules to
  the deltas; the cross-capability authority (the site's deadline, the pool's value) to
  `ARCHITECTURE.md`; operator procedure (the tag, the reclaim, the clock bound, the
  upgrade) to the operator handbook; the commit's repeat-rule exception to a guidance file
  beside `site-capacity`; D4 and D9 have no permanent home (the promotion record). The
  release's notes are the release pull request's description, not a document closeout
  writes (D8's row). The permanent documents written in implementation and at closeout
  were read and an added-line scan for "now", "no longer", "new", "added", decision ids
  and change names found none; `storefront-publication`'s "One per-clause step" paragraph,
  which still said the pool's value replaced the clause's, and the roadmap's and index's
  same claim were rewritten to the cap.
- [x] 9.4 Narrative compression: shorten completed-task notes to final behaviour, material
  validation evidence, deferred work and destinations, moving any rationale into
  `design.md` first.
  Done: sections 1–8a's notes compressed (`tasks.md` 1329 to about 870 lines). Departures
  from the plan, debugging narratives (the lapse at the deal's own deadline, the lane's
  event-delivery cycle), the test rigs' rationale and the version-bump lesson moved first
  to `design.md`, "Implementation notes", grouped by the decision each refines; each "for
  the round's review" item is kept as a final limit on its task, and the two publication
  limits are also unowned rows in `openspec/changes/README.md` (9.6). Handoff entries a
  later section superseded and session-only tips were dropped.
- [x] 9.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 8, update the gap row
  "No site enforces a delivery deadline" to its closed state and the accepted limitations'
  sentences on the delivery deadline (the site's deadline runs from its own commit; the
  published term is the clause's capped at the pool's; a lease whose deal accepted no
  deadline in a pool that states none has none), and name the update in the
  design-promotion record.
  Done. Goal 8: the gap row leaves the table and the change leaves "Done when"'s list, as
  the roadmap's own rule has a completed change's row absorbed into the current state; the
  current state gains the site's enforcement (anchor, ceiling, providers' defaults, the
  reclaim and the lapse report's classification) and its terms paragraph states the
  clause's deadline capped at the pool's in place of "its pool's, else its clause's"; the
  accepted limitation's two clauses, before and after this change landed, become one
  present-tense statement (the site's own anchor, the clock bound, the cap, and no deadline
  for a deal accepting none in a pool stating none). Named in the promotion record.
- [x] 9.6 Campaign index currency: update this change's row in `openspec/changes/README.md`
  (status, notes, deliverable) and its campaign's graph; run `make check-change-index`;
  name the update in the design-promotion record.
  Done. The row is `in closeout`, its notes the closeout state (validation, deltas,
  promotion, versions) and its deliverable unchanged; the campaign graph marks the change
  in closeout and the campaign prose states the cap. Two unowned rows under "Unowned work
  found by `enforce-delivery-deadlines-at-the-site`": a VM listing created naming only a
  resource publishes its clause's deadline uncapped (7.2's limit), and a compute once
  option with no deadline and a window short of the authority's minimum refuses its whole
  candidate (6.2's limit). No other row's `Depends on` or status changed; none lists this
  change. `make check-change-index` passed.
- [x] 9.7 Packaging: run `make check-packaging`, then `make check-architecture-change
  CHANGE=enforce-delivery-deadlines-at-the-site`, and resolve every failure (`openspec/README.md`,
  "Packaging").
  Not done; returns the change to implementation (closeout, 2026-12-01). `make
  check-packaging` passed (locks, environments, layers, scope, dependencies, kinds, release
  declaration, time reads), and `make check-architecture-change
  CHANGE=enforce-delivery-deadlines-at-the-site` passed: the change owns no architecture
  row. The change bumps no package version, though, and no check catches the bumps it
  owes. Read against `marketplace-v0.4.0`'s bill of materials and
  `docs/guidance/repository/package-versions.md` ("A version changes when its contents
  change"; "Before 1.0.0"), with `docs/guidance/engineering/versioning.md` ("One bump per
  unit of work"):
  - `arkhai-compute` (`domains/compute`) is still at 0.3.0, the version `marketplace-v0.4.0`
    recorded, and its `end_classification.py` changed: `classify_site_end` and
    `site_classification` take new required arguments (`deadline`, `payment_unobserved`,
    `ends`), and it gains `ClassifiedEnd`. That is an incompatible change, so it owes a
    minor bump, to 0.4.0. Until then the next load's `make check-release-versions` refuses
    it: same version, different bytes. Its callers, `arkhai-vms-storefront` and
    `arkhai-bare-metal-storefront`, both still on `arkhai-compute>=0.3.0`, raise their
    floor to the bumped version.
  - `arkhai-kit-settlement-runtime` (`kit/settlement-runtime`) is at 0.8.2. That is a
    patch bump `dev` made from the released 0.8.1. This change replaced
    `derive_rate_preset`'s `delivery_deadline_seconds` argument with `pool_deadline:
    PoolDeliveryDeadline` and added `PoolDeliveryDeadline` and
    `published_delivery_deadline`. That edit is incompatible and needs a larger bump than
    the one the package has, so it owes the minor bump, to 0.9.0. The exact pins
    `==0.8.2` move with it (`arkhai-kit-arkhai-payments`, `arkhai-core-buyer`,
    `arkhai-kit-config`, `arkhai-kit-contact-exchange`, `arkhai-vms-buyer`,
    `arkhai-bare-metal-buyer`). `arkhai-vms-storefront` and `arkhai-bare-metal-storefront`
    publish through the cap that `ClausePublication.publish` applies, which is new in
    this version. Their direct floors, `>=0.8.0`, rise to 0.9.0, as `versioning.md`'s
    "Before 1.0.0" asks of a consumer that depends on the new behaviour.
  - `arkhai-compute-delivery` relies on `selected_end` excluding echoes, which
    `arkhai-kit-deal-servicing` 0.5.0 holds and the released 0.4.0 does not. Its floor
    `>=0.4.0` should rise to `>=0.5.0`.
  - The other packages the change touched were already bumped on `dev` past what 0.4.0
    recorded, by a step as large as this change's edits need, and their consumers' floors
    already name those versions. That includes `arkhai-compute-provisioning-contracts`
    0.18.0: `e2e-tests` already requires `>=0.18.0`, so section 8's handoff about raising
    its floor at closeout is already met.
  Fix round (implementation): make these bumps, pins and floors, relock the projects
  they touch, and run `make check-version-bumps`, `make check-packaging` and the suites
  `change-workflow run pre-commit` runs. Closeout edits no `pyproject.toml` or lock.
  Done on `6adbb3abe`, after section 8a: `make check-packaging` passed (locks,
  environments, layers, scope, dependencies, kinds, release declaration, time reads);
  `make check-architecture-change CHANGE=enforce-delivery-deadlines-at-the-site` passed
  (owns no architecture row); `make check-version-bumps` passed (every version the change
  moves since `dev` moves one step: `arkhai-compute` 0.4.0, `arkhai-kit-settlement-runtime`
  0.9.0, `arkhai-kit-arkhai-payments` 0.10.0); and, the change having touched
  `.agents/workflow.toml`, `make check-agent-skills` passed. `change-workflow run
  pre-archive` passed.
- [x] 9.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios that exercise the change — `e2e_vm_activation_lapse`
  and those named on sections 2–7's `End-to-end:` lines — from that validation's record
  (`openspec/README.md`, "End-to-end pipeline").
  Done, from `reviews/52-validation.md` (passed; triaged with review 53): `e2e.yml` run
  46849477887 at `ab54c8958`, `success` — e2e-vm 522 passed, e2e-bare-metal 252 passed,
  e2e-apicredits 4 passed, native-ansible-gate passed; local (check-packaging, `make
  test`) and Helm (render, release, scenario pod, payments and mediation checks) passed
  on the same tree. Scenarios exercising the change, all passed in the pipeline:
  `e2e_vm_activation_lapse` (the lapse end to end); `e2e_vm_payment_deal`,
  `e2e_vm_payment_purchase`, `e2e_vm_recurring_purchase`, `e2e_bare_metal_payment_deal`,
  `e2e_bare_metal_recurring_purchase`, `e2e_bare_metal_mock_deal` and `e2e_deal` (the
  accepted deadline committed and recorded, the 300-second clause published under each
  pool's default); `e2e_compute_dynamic_listings` and `e2e_listing_shapes` (the
  projection the deadline joins). No section owes an observation by validation. The
  record names `ab54c8958`, the pre-closeout commit; `HEAD` since differs only in the
  change index and closeout's documents, so it describes the code the closeout commit
  carries.
- [x] 9.9 Promotion: write the permanent documents and complete the design-promotion
  record:
  - D1: `openspec/specs/site-capacity/architecture.md`, "Reservation lifecycle" (the deadline,
    its anchor, the ceiling and the clock bound); an exception row for the commit's repeat
    rule against `docs/guidance/engineering/adversarial-design.md`, "A retry is the same
    request", in a new guidance file, `exceptions.md`, created in `openspec/specs/site-capacity/`;
    `docs/development/ARCHITECTURE.md`, "Site authority".
  - D2: `openspec/specs/site-capacity/architecture.md`, "Reservation lifecycle";
    `openspec/specs/physical-provisioning/architecture.md`, "Proof-driven release";
    `docs/development/ARCHITECTURE.md`, "Recovery workers".
  - D3: `openspec/specs/resource-pool-management/architecture.md`, "Capacity bounds and
    listing terms"; `openspec/specs/resource-pool-management/configuration.md`, "Pool
    definitions" (the tag and the providers' defaults); `openspec/specs/site-capacity/architecture.md`,
    "Declared capacity and connection identity" (the facts the port carries);
    `openspec/specs/site-capacity/testing.md`; `docs/development/ARCHITECTURE.md`,
    "Resource pools"; `docs/operator-handbook.md`, "Pool definitions" (written in 8.3).
  - D4: no permanent destination — a boundary between two changes.
  - D5: `openspec/specs/physical-provisioning/architecture.md`, "Lease-end report delivery";
    `openspec/specs/site-capacity/architecture.md`, "Intended-end evidence"; the lapse's
    classification in `openspec/specs/deal-lifecycle/architecture.md`, "Site evidence and
    retention", and the selection rule (an echo is never the deal's end) in its "One end
    instant, transactional admission"; the storefronts' `no_deal` acknowledgement in
    `openspec/specs/physical-provisioning/architecture.md`, "Lease-end report delivery".
  - D6: `openspec/specs/compute-delivery/architecture.md`, "Commit and hold adoption",
    and, in its "Position", a draw.io diagram (source beside SVG under
    `openspec/specs/compute-delivery/`) of the library's responsibilities, its runtime
    dependencies and the ports each storefront supplies, noting that the clock tests' site
    rig is development-only (28 O1);
    `openspec/specs/storefront-publication/architecture.md`, "Compute terms of sale" (the
    projected value and the held pool).
  - D7: `openspec/specs/storefront-publication/architecture.md`, "One per-clause step for both
    compute domains"; `openspec/specs/settlement-configuration/configuration.md`, "Settlement
    consumer configuration and cutover", the paragraph on a recurring option's delivery
    deadline; `docs/seller-quickstart.md`, "Offering on-demand and spot", the delivery
    deadline and dispute window bullets; `docs/development/ROADMAP.md` (9.5).
  - D8: `docs/operator-handbook.md`, "Upgrading a deployment" (written in 8.3); the release
    handbook's notes for the release that carries this change.
  - D9: no permanent destination — a defect fix under an existing rule.
  - The `spec.md` of `site-capacity`, `resource-pool-management`, `physical-provisioning`,
    `compute-delivery`, `compute-provisioning-contract`, `storefront-publication` and
    `deal-lifecycle` are written by the archive; run `make check-spec-index
    CHANGE=enforce-delivery-deadlines-at-the-site`.
  Done: every destination above written, each named with its anchor in `design.md`'s
  "Design promotion record". D1: `site-capacity`'s "Reservation lifecycle" (anchor,
  ceiling, decision-transaction read, the unrecordable deadline refused, the record never
  moving, the two anchors and the clock bound) and the new `exceptions.md`
  (`[repository, adversarial-design]`, one `overrides` row against "A retry is the same
  request"); D3 also in `site-capacity`'s "Declared capacity and connection identity" and
  `testing.md`'s new "Activation deadline and the expiry claim". D5's selection rule in
  `deal-lifecycle`'s "One end instant, transactional admission" and `compute-delivery`'s
  "The end hand-off". D6's diagram is `openspec/specs/compute-delivery/delivery-path.drawio`
  beside `delivery-path.svg`, generated in the repository's draw.io style and embedded in
  "Position" (28 O1). D7's known limits are stated in `storefront-publication`'s "The
  pool's delivery deadline" and "One per-clause step". D8's release notes are the release
  pull request's description, written at release (release handbook, "The release pull
  request"); nothing to write at closeout. No capability touched has an `index.md`, so no
  index entries; the capability index (`openspec/specs/README.md`) lists spec and companion
  only and is unchanged. `make check-spec-index
  CHANGE=enforce-delivery-deadlines-at-the-site` passed.
  Closeout review 58 F1: the requirement "A compute option's delivery deadline is its
  clause's, capped at its pool's" promised a per-option refusal for every short window,
  wider than D7 and the code. Its last sentence now governs an option that publishes a
  deadline, and a scenario states that a once option with no deadline and a window short of
  the authority's minimum refuses its whole candidate (6.2's limit, still an unowned row),
  in `openspec/specs/storefront-publication/spec.md` and this change's archived delta alike.
- [x] 9.10 Guidance placement: read the guidance the change added — the exception row in
  the new `exceptions.md` in `openspec/specs/site-capacity/` — against the layer test and exception
  placement; run `make check-guidance`.
  Done. The row is an exception to an engineering rule applying to one capability's commit,
  so it sits beside `site-capacity`'s `spec.md`, tagged `repository`, citing the
  engineering rule downward; no other guidance file was added, moved or rewritten (the
  companions and configuration files are description, not guidance).
  `change-workflow check guidance enforce-delivery-deadlines-at-the-site` and `make
  check-guidance` passed (104 guidance files, 6 exception rows).
- [x] 9.11 Documentation citations: run `make check-doc-citations
  CHANGE=enforce-delivery-deadlines-at-the-site` and resolve every match; then
  `change-workflow openspec validate enforce-delivery-deadlines-at-the-site --strict`.
  Done: `change-workflow check citations` and `make check-doc-citations
  CHANGE=enforce-delivery-deadlines-at-the-site` passed, and `change-workflow run
  pre-commit enforce-delivery-deadlines-at-the-site` (the OpenSpec strict validation
  among its checks) passed before the archive.
- [x] 9.12 Archival: `change-workflow openspec archive enforce-delivery-deadlines-at-the-site
  -y`, merging the deltas into the seven capabilities' `spec.md`.
  Done: the deltas were compared with the permanent specifications first — none of the
  nine added requirements was there and the eleven modified ones held their earlier text —
  so they merged, without `--skip-specs`. `change-workflow openspec archive
  enforce-delivery-deadlines-at-the-site -y` archived the change as
  `openspec/changes/archive/2026-12-02-enforce-delivery-deadlines-at-the-site/` (+9, ~11,
  2 renamed: deal-lifecycle's delivery-deadline requirement and storefront-publication's
  compute-option requirement). Each merged requirement's text equals its delta's, no
  requirement heading appears twice, and no requirement the change did not touch changed.
  The index row links the archived directory, and the archived `design.md` and `tasks.md`
  relative links gained the directory level the move added. `change-workflow run
  pre-commit enforce-delivery-deadlines-at-the-site` passed after the archive.
