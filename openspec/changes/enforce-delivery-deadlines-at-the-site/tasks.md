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
  Done. `validate_delivery_deadline` and `stated_delivery_deadline` sit beside the hold
  and SLA checks in `hints.py`, with `DELIVERY_DEADLINE_SECONDS_POLICY_TAG` and
  `NO_DELIVERY_DEADLINE`; `_require_valid_policy_tags` and `_validate_document` (code
  `invalid_delivery_deadline`) both call the one check. Unit (`test_hints.py`,
  `test_pool_models.py`): both accepted forms and zero, negative, fraction, whole float,
  null, booleans, numeric and other strings, list refused — passed; the API models refuse
  as they are built, so no refused write reaches the service. Library integration
  (`test_resource_pool_service.py`, `TestDeliveryDeadlineOnBothWriteSurfaces`): a refused
  value through document import leaves the stored pool unchanged and reports
  `invalid_delivery_deadline` at the tag's path; both stated forms persist through the
  pool API and through import — passed; `change-workflow run test-before` showed the
  refusals failing at `a3febb9dd`. Beyond the plan:
  `stated_delivery_deadline` reads a stored value the check refuses as nothing stated, so a
  pool stored before the tag was read (policy tags were free-form) resolves its provider's
  default rather than failing a commit or the projection.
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
  Done, with the resolver in its own module beside `host_requirement.py`,
  `kit/resource-pools/src/market_resource_pools/delivery_deadline.py`
  (`resolve_delivery_deadline`, `ProviderDeliveryDeadlines`), exported from
  `market_resource_pools` for section 4's projection; `ResourcePoolFacts` takes
  `delivery_deadlines` beside `host_requirement` and `StoredPoolFacts` gains
  `delivery_deadline_seconds` (a missing pool resolves none). Unit
  (`kit/resource-pools/tests/unit/test_delivery_deadline.py`): every branch of the
  resolver, a changed default, and a stored refused value resolving the default — passed.
  Library integration (`test_pool_facts.py`): the listed scenarios through stored rows
  read by `ResourcePoolFacts` — passed; "A pool of a provider with no default states a
  number" is shown there for its resolution only, its write being 1.1's provider-neutral
  check.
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
  through each `runtime.py`; the container merges them with `_merge_delivery_deadlines`
  (the duplicate refusal shared with the host requirement as `_merge_provider_declarations`)
  into a `delivery_deadlines` provider handed to `ResourcePoolFacts`. The API-credits
  composition and the example already build `ResourcePoolFacts()` with none; the API-credits
  docstring now says so. Unit: `test_bundle_declarations.py` in each adapter's
  `tests/unit/` (the bare-metal adapter's other tests sit flat in `tests/`); the
  provisioning service's `test_authority_composition.py` holds the ledger's reader to the
  merged declarations; the API-credits `test_composition.py` holds its reader to none —
  passed.
- [x] 1.4 Verification point: `make -C kit/resource-pools-contracts test`, `make -C
  kit/resource-pools test`, both adapters' suites, `make -C provisioning/compute/service
  test` and `make -C domains/apicredits/service test` pass (unit and library integration).
  End-to-end: none exercises the tag directly; every VM and bare-metal lane pool states
  nothing and so resolves its provider's default from here on, which sections 2–4 make the
  site act on.
  Done: `make -C kit/resource-pools-contracts test` (563 passed), `make -C
  kit/resource-pools test` (147 passed), the VM adapter (302 passed) and bare-metal adapter
  (146 passed) suites, `make -C provisioning/compute/service test` (704 passed) and `make -C
  domains/apicredits/service test` (148 passed). End-to-end confirmed as planned: no lane
  scenario states the tag, so every lane pool resolves its provider's default.

Handoff (section 1):
- The tag has no upper bound (D3 states none), so a value past what a `datetime` can add
  overflows at commit; section 2 decides what the commit does with one.
- The fresh-context check's comment findings on behaviour later sections add — the
  ceiling, the projection, the API-credits ledger recording no deadline — were kept, as
  the round's first session lands them together; the bundle comments naming publication's cap
  (section 6) were reworded to what holds without it. `delivery_deadline.py` cites
  `resource-pool-management`'s heading that the archive writes.
- `make test` inside `change-workflow run pre-commit` ran about ten minutes; a background
  run needs a timeout above the 10-minute default.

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
  appended to `market_site.migrations.MIGRATIONS`, which both chains compose in place;
  `capacity-reservation-lifecycle-hardening` has not landed, so no ordering arose. The
  engine applies pending migrations by ID, so its place among the provisioning chain's
  site migrations reaches a database at 0.4.0. Library integration (migration chain):
  `test_a_0_4_0_lease_carries_no_activation_deadline` in the provisioning service (a
  0.4.0 database's leased row reads null, and ends as a fresh database's schema;
  `_THROUGH_0_4_0` now excludes the new migration) and `TestTheActivationDeadline` in the
  API-credits service (its floor `ddl.sql` database adopted and brought forward by every
  other migration) — passed. `DEPLOYMENT_AND_CONFIG.md`'s list of migrations after the
  baseline gains the migration.
- [x] 2.2 Add the resolved delivery deadline to `PoolFacts` in
  `kit/site/src/market_site/pool_facts.py` and to `kit/site/tests/pool_facts_double.py`, so
  `provisioning/compute/service/tests/unit/test_authority_composition.py` holds
  `StoredPoolFacts` to the new member. Verify that composition test passes (D3, "The
  resolved value is a pool fact").
  Done: `PoolFacts.delivery_deadline_seconds` and the double's `PoolRecord` field (default
  none). The provisioning service's `test_the_pool_authoritys_reader_answers_the_sites_pool_facts_port`
  (unit) passes with the member on both.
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
  Done. `CommitRequest.delivery_deadline_seconds` is a `StrictInt` greater than zero;
  `ledger.commit` opens `_begin_decision_transaction`, and for a first commit naming a
  lease end `_activation_deadline` reads the bound bucket's pool through the port, refuses
  above the pool's value, and returns the later of the commit instant and the lease start
  plus the accepted value, else the pool's. Library integration (`test_ledger.py`): each
  listed scenario, a lease with no negotiated start, activation and truncation leaving the
  deadline, a rebinding to a bucket in another pool leaving it, the pool read made while
  no other connection to the database file can begin writing (a reader over a file
  database trying `BEGIN IMMEDIATE` with no wait), and a repeat reading no pool — passed.
  Library integration through the typed client under the admission core
  (`test_capacity_routes.py`): the refused commit answers 409 with the reservation
  `reserved` and no deadline; zero and a negative answer 422 through the client, and a
  fraction, a string and a boolean, which the client's argument does not admit, answer
  422 raw — passed. Beyond the plan: a deadline, accepted or the pool's, past what a
  `datetime` can hold is refused as a conflict with nothing written rather than raising
  out of the commit (section 1's handoff), which neither D1 nor the delta states — for the
  round's review; `SiteCapacityClient.commit` gained the `delivery_deadline_seconds`
  argument now, which the 409 case needs, leaving section 5 the delivery path's use of
  it. The recorded instant is written in UTC whatever offset the lease start named.
- [x] 2.4 The site's reservation view carries `activation_deadline_utc`, null where none is
  recorded, so the commit's answer carries it; `kit/site-client`'s reservation model
  (`kit/site-client/src/market_site_client/client.py`) passes it through. Verify with a
  route test in `test_capacity_routes.py` that the commit's signed answer carries the
  recorded deadline, and a `kit/site-client` test that the client's result keeps it (D5,
  last bullet).
  Done: `_reservation_payload` carries `activation_deadline_utc`, so every reservation view
  and the commit's answer show it. Library integration through the typed client
  (`test_capacity_routes.py`): the commit's verified answer carries the recorded deadline —
  passed. Unit (`kit/site-client` `test_opacity.py`, over its fake site): the client sends
  the accepted deadline, omits it when none, and returns the answer's
  `activation_deadline_utc` — passed.
- [x] 2.5 Verification point: `make -C kit/site test`, `make -C kit/site-client test`, the
  provisioning service's and the API-credits service's migration chain tests, and
  `make -C provisioning/compute/service test` pass (library integration, application
  integration through the typed client, migration chain). End-to-end: every VM and
  bare-metal lane deal now commits with a recorded deadline (`e2e_deal`,
  `e2e_vm_payment_deal`, `e2e_vm_payment_purchase`, `e2e_bare_metal_mock_deal`,
  `e2e_bare_metal_payment_deal`); their passing shows the commit still succeeds for every
  lane deal.
  Done: `make -C kit/site test` (452 passed), `make -C kit/site-client test` (70 passed),
  `make -C domains/apicredits/service test` (149 passed, its chain test among them) and
  `make -C provisioning/compute/service test` (705 passed, its chain test among them).
  End-to-end: the scenarios are as planned, and no lane ran in this session; validation's
  pipeline run is their evidence. Until section 5 no storefront sends the accepted
  deadline, so each lane commit records its pool's provider default (VM 1800 s, bare metal
  7200 s) from its own commit.

Handoff (section 2):
- The commit refuses, as a conflict, a deadline past what a `datetime` can hold, whether
  accepted or the pool's (`_activation_deadline`); neither D1 nor the delta states it, so
  the round's review may move it to a bound on the wire model and the tag instead.
- The commit route is declared to run again on an exact retry; a repeat answers the
  recorded deadline without reading the pool, which `test_a_repeated_commit_returns_the_recorded_deadline_judged_against_nothing`
  holds after a pool change and a clock step.
- The route tests reach the pool double as `authority.ledger._pool_facts`, as
  `test_ledger.py`'s `_pools` does; `kit/site-client`'s deadline test sits in
  `test_opacity.py` beside the other commit-body test, over its fake site, whose
  `activation_deadline_utc` attribute states what the site would record.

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
  deadline; each view it returns already carries `lease_end_utc`,
  `activation_deadline_utc` and `activated_at_utc`, from which
  `market_site.LeaseObservation.of` builds the observed values. Library integration
  (`kit/site/tests/integration/test_lease_due_claim.py`): due at exactly the deadline
  instant and not a second before, a stopped storefront's lease due, an activated lease
  and a lease with no deadline due only at their end, and an overlapping reserve refused
  while a lease past its deadline is unreleased and admitted once it is released —
  passed.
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
  Done. `release`, `record_release_failed` and `begin_releasing` take `observed`
  (`LeaseObservation`) and refuse, before any write, guard call or report, when the lease's
  end, deadline or activation differs; the port's three wrappers and both protocols carry
  it. Library integration (`test_lease_due_claim.py`: one ledger, as the provisioning
  service composes one for its lifecycle and its activation route, over a file its chain
  built, with the eventing recorder and a release guard recording its calls): for each of
  the three transitions through `LedgerSiteAuthority`, activation before the claim refuses
  it with the lease `leased`, no lease-end record, no capacity event, no site event and no
  guard call; the claim before activation leaves activation refused and one lapse report;
  a truncation between read and claim refuses it the same way and the lease stays due; a
  transition without observed values proceeds on state alone; and an activation arriving
  while the claim is paused between its read and its write, inside the ledger's
  serialization, waits for it and is refused (each step signalled by an event, every
  wait bounded) — passed.
- [x] 3.3 A failure that takes a reservation out of `leased` with an end context first
  records, in the same transaction, the lease-end report the context names under the
  transition key a release and `begin_releasing` use, then its own `release_failure`
  report. Verify with library-integration tests in
  `kit/site/tests/integration/test_ledger_events.py`: "A release fails directly at the
  activation deadline", the same pair for a lease claimed at its end, and a repeated
  failure creating no further event (D5; `site-capacity`'s "Every ending transition
  records one event").
  Done. `record_release_failed` records, from `leased` with an end context, the context's
  report under key `end` first, then its `release_failure` report with cause
  `release_failed`, the context's claimed deadline and phase, and the failure's reason;
  the failure report's cause is now always `release_failed`, whatever cause the context
  names. Library integration (`test_ledger_events.py`): the pair for an activation lapse
  and for a lease end, both from `leased`; a repeated failure refused with no further
  report; a failure after `begin_releasing` recording only its own; a failing recorder
  rolling both back — passed; `change-workflow run test-before` showed the first three
  failing at `a3febb9dd`.
- [x] 3.4 Verification point: `make -C kit/site test` passes (library integration). End-to-end:
  none until section 4 has the lifecycle pass the observed values; the lapse itself is
  section 8's scenario.
  Done: `make -C kit/site test` (478 passed); `make test-compute-provisioning` (629
  passed) against the rebuilt site wheel, the lifecycle's code unchanged;
  `change-workflow run pre-commit` passed every suite (`make test`) and refused only
  docstrings saying "no longer", reworded after it, then `make -C kit/site test` and `make
  check-repository` passed. End-to-end as planned: none until section 4.

Handoff (section 3):
- Until section 4, the lifecycle's `_mark_release_failed` passes an end context whose cause
  it has already set to `release_failed`, so a direct failure out of `leased` now records
  an `end` report carrying that cause before its own; section 4 passes the end context
  unmodified, which the ledger now turns into the failure's report itself.
- The claim is atomic against activation through the ledger's lock, which the provisioning
  service's one ledger holds for its lifecycle and its routes alike; the transitions take
  no SQLite writer slot of their own, so two ledgers over one file would not be.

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
  Done. `_run_cycle` builds a `LeaseObservation` and the end context (`_due_end_context`:
  `activation_lapsed`/`activation` with the deadline as claimed deadline and effective
  instant where an unactivated lease's deadline came strictly before its end;
  `expiry`/`lease` at the end otherwise, so the end wins a tie) for each due lease, and
  passes the observation on the direct release (both attempts), `begin_release` and
  every `_mark_release_failed` of that first move, the submit-error path included, which
  now also passes the due end context; `_mark_release_failed` passes the end context
  unmodified, the ledger setting cause `release_failed`. A refused transition yields to
  the current state as before, writing nothing. Library integration (`test_release.py`,
  the lifecycle over the real ledger through `LedgerSiteAuthority`, the real release
  executor and status port, the time source injected): "A storefront stops before
  delivery" and "The watchdog claims an activation lapse" (released with one lapse
  report, capacity returned with its own `released` capacity event), "A storefront stops
  after activation", "A create is in flight at the deadline" (claimed into `releasing`
  under the fulfillment with capacity held; once the create lands the releasing pass
  begins its teardown, capacity still held; once torn down, released), "Activation lands
  between the due read and the release" (a site port activating after its due read; on
  the direct-release, teardown and unreleasable paths: nothing written, no report, no
  teardown begun), "The release fails at the claim" (both reports, the `release_failed`
  one with the lapse's deadline and phase; their order is `kit/site`'s
  `test_ledger_events.py`'s to show, as this suite's ledger records no events), "Deadline
  and end coincide" (`expiry`/`lease`) and "No report has reached the storefront" (an
  unreachable storefront leaves the claim and release standing) — passed. Unit
  (`test_lease_lifecycle.py`, its fake site recording each end context): the lapse, an
  activated lease past its end, a deadline after the end, a deadline at the end, and a
  lease neither passed — passed.
- [x] 4.2 The compute contract's lease view gains the optional `activation_deadline_utc`
  (`provisioning/compute/contracts/src/compute_provisioning_contracts/contracts.py`), filled
  from the reservation (`provisioning/compute/src/compute_provisioning/leases.py`), never
  defaulted. Verify with a contracts unit test that a reader of the current major reads a
  view without it, and a lease-route test in the provisioning service that both a lease with
  a deadline and one without read correctly ("A lease with a deadline is read", "A lease
  with no deadline is read").
  Done: `LeaseView.activation_deadline_utc`, optional, filled by `lease_view` from the
  reservation without a default. Unit (contracts): it crosses the wire, and a view without
  it reads none on the current major — passed. Application integration (the provisioning
  service's `test_leases_api.py`, through its typed clients): a lease committed with 900
  seconds reads the site's recorded instant through the seller's get and the operator's
  list; a lease whose column is null, as one committed before the column, reads none —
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
  Done. `load_capacity_pool_metadata` takes the providers' defaults (`main.py` passes the
  container's `delivery_deadlines`) and writes each pool's resolved value through
  `resolve_delivery_deadline`, omitted when none; `_POOL_METADATA_FIELDS` allows it.
  Unit (`kit/site` `test_projections.py`): the field passes the allowlist and a change to
  it alone advances the revision and digest. Unit (the provisioning service's
  `test_capacity_inventory.py`, over its mocked session; the defaults are a required
  argument): a pool stating nothing projects its provider's default, a stated number
  projects that number, and a pool stating `none` or of a provider with no default
  projects no key — passed. Application integration (the provisioning service's
  `test_capacity_api.py`, through its typed clients): a VM pool stating nothing projects
  1800 and one stating `none` no key, the projection passing
  `validate_resource_pool_projection`, which now checks a present value is positive
  seconds; a commit one second above the projected value answers 409 and one at it records
  a deadline — passed. `kit/site-client`'s `build_resource_pool_row` takes the field for
  section 7's consumers, and its fixture tests (unit) show the validator refusing zero, a
  negative, a boolean and a string there — passed. The service's integration conftest composes its ledger's reader
  with the container's provider defaults, as production does.
- [x] 4.4 Verification point: `make test-compute-provisioning-contracts`, `make
  test-compute-provisioning`, `make -C provisioning/compute/service test` and `make -C
  kit/site test` pass (library integration, application integration of the lease routes).
  End-to-end: the lane deals of section 2's list, now under a watchdog that reads deadlines;
  `e2e_compute_dynamic_listings` and `e2e_listing_shapes` read the projection the field
  joins. Their passing shows no delivered lease is reclaimed and the projection still
  publishes.
  Done: `make test-compute-provisioning-contracts` (196 passed), `make
  test-compute-provisioning` (643 passed), `make -C provisioning/compute/service test`
  (729 unit and 707 integration passed), `make -C kit/site test` (479 passed) and `make -C
  kit/site-client test`. End-to-end: the scenarios are as planned, and no lane
  ran in this session; validation's pipeline run is their evidence. `change-workflow run
  pre-commit` passed; the fixture tests and the fixture's docstring line were added after
  it, then `make -C kit/site-client test` (74 passed) and `make check-repository`
  passed. The expectation it tests: a lane lease activated before its deadline is due only at its end, and no lane
  deal leaves an unactivated lease past its deadline while the watchdog runs, which 8.2
  checks across the lanes.
  Fix (triage of implementation review 26, 26 F2, beyond the plan's file list): the
  API-credit host's projection now carries the deadline its pools resolve, as the compute
  host's does: `load_pool_directory`
  (`domains/apicredits/service/src/apicredits_service/db/database.py`) resolves each
  pool's tag through `resolve_delivery_deadline` with no provider default, as its
  pool-facts reader has none, and omits the field where none resolves. Library integration
  (`domains/apicredits/service`'s `test_default_pool.py`,
  `test_the_projection_carries_the_deadline_a_pool_resolves`): a pool stating nothing
  projects no deadline, one stating 1800 projects 1800 — passed; `make -C
  domains/apicredits/service test`, 150 passed. `change-workflow run test-before --at
  c545a2ee7` failed it there, on the missing field.

Handoff (section 4):
- A retried release (`retry_release`) of an unactivated lease past its deadline, with no
  end context of its own, now builds an `activation_lapsed` context through
  `_due_end_context`; its `end` report exists already wherever the claim recorded one, so
  only a lease failed before this change could gain one.
- `kit/site-client`'s projection fixture builds and validates `delivery_deadline_seconds`;
  section 7's reader of it lives in `kit/resource-pools-contracts`.
- The provisioning service's integration conftest builds its own ledger beside the
  container's; a fact the container's reader gains must be added there too.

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
  `CapacityEffects.commit`, which passes it to the aggregate client; `capacity_remote.py`
  holds no commit, so nothing changed there. Beyond the plan's file list, the path's
  aggregate client, `core_storefront.aggregation.AggregateCapacityClient.commit`, and the
  `SiteCapacityAuthority` protocol in `core_storefront/capacity.py` carry the argument to
  the site client, without which it never reached the site; the VM storefront's delivery
  fake accepts it. Library integration (`test_drive_commit.py`, the path over the real
  servicing journal and the suite's fake site, which now records each commit's deadline):
  1800 seconds on the first attempt and on the retry after a lost acknowledgement, with no
  commitment instant (the fake's signature admits none); none for a deal accepting none; a
  3600-second deal whose commit the fake refuses with a 409, as the site refuses one above
  its pool, ended as `start_failure` under `delivery:commit-refused:res-1` with the 409
  retained, a terminate intent journaled, the reservation released and nothing dispatched
  — passed. That case shows the path's handling of the refusal; the
  ceiling itself is the site's, proven in section 2. Unit:
  `kit/capacity-publication`'s `test_capacity.py` (the bound site receives the deadline)
  and `core/storefront`'s `test_aggregation.py` (the owning site receives it) — passed.
  The suite's `Rig.another_deal` gives a second deal its own payment adapter, which is
  bound to one negotiation id.
- [x] 5.2 Under clock doubles in the delivery path's integration suite, prove "The site's
  deadline follows the deal's when the start has passed" (the site's deadline after the
  record's in real time whatever the clocks' offset, ahead or behind) and "A future start
  bounds the site's deadline by the clocks' offset" (no more than the offset before), with
  the site served by its library composition (D1's Why; design review 15, F2).
  Done (`domains/compute/delivery/tests/integration/test_commit_clocks.py`, library
  integration): the path commits through the production `AggregateCapacityClient` and
  `SiteCapacityClient` over `ASGITransport` to `kit/site`'s capacity router over a real
  ledger on a file its migrations built, under the admission core with the site's route
  contracts, as `domains/bare_metal/storefront/tests/integration/test_site_reservation.py`
  composes it; a small reader double stands in for the pool authority. The storefront reads
  the rig's clock and the site the process time source, installed at an offset from it
  (-3600, -300, 0, 60 and 300 seconds); dispatch is scripted pending so the drive stops at
  the commit. Start passed (approval 600 s after the start, commit 300 s later): the site's
  deadline, moved back by the offset, falls after the delivery record's for every offset.
  Future start (commit an hour before it): the record's deadline less the site's equals the
  offset, so no more than it when the site is ahead and after it when behind — passed. The
  offset lies between the storefront's journal and the site: the signed hop reads the
  process source at both ends, so it never crosses that hop. The site's tables are built
  through a chain of its baseline and migrations. The compute-delivery dev group gains
  `arkhai-kit-site` and the distributions the test imports, schema migrations among them.
- [x] 5.3 `classify_site_end` (`domains/compute/src/arkhai_compute/end_classification.py`)
  reads phase `activation` as an activation lapse only under cause `activation_lapsed`, and
  an `activation` report under `release_failed` as an echo of the end already classified.
  Verify with unit tests in `domains/compute` for "The site reclaims a lease the storefront
  never delivered", "A teardown fails after a lapse" and "A release fails at the site's
  claim", and the echo, pending and seller-failure branches D5 lists.
  Done. A report with phase `activation` is classified by its cause alone
  (`_activation_end`): under `activation_lapsed` it echoes the storefront's own
  `delivery_deadline` end recorded at or before its instant, else the earliest lawful end at
  or before it; else stays pending where the deal's own deadline passed at or before its
  instant, unrecorded; else is `activation_lapse` where nothing was available and no
  payment observation is awaited, else stays pending; under `release_failed` it echoes the
  `lease_ended` end classified at the same instant, and stays pending until that one is;
  any other cause is pending. `classify_site_end` and `site_classification` take the
  classified ends (`ClassifiedEnd`, built by `site_classification` from the requests and
  their classifications, whose protocol now names `lawful`), the deal's own `deadline` and
  `payment_unobserved`.
  Beyond the plan's file list: the pending branch's wait is end service's own rule, so
  `kit/deal-servicing`'s journal exports it as `payment_unobserved(session, record,
  instant)` (a deal not once-only awaits an observation made at or after the instant; a
  once-only deal, or one with no seller projection, never waits), which its deadline
  barrier now calls at the deadline and both storefronts' callers (the VM
  `end_classification.py` and the bare-metal `lifecycle.py`) call at the report's instant.
  Beyond D5, for the round's review: a missed deadline the storefront recorded at a later
  instant than the report's leaves the report pending, not echoed — the journal refuses a
  controlling end later than the report it controls (`_validate_controlling`), and a site
  clock behind the storefront's by more than the gap between approval and commit names
  such an instant, while falling through would file a second seller failure. Likewise
  beyond D5: a lapse reported after the deal's own deadline passed, before end service
  recorded it, waits, since end service records that missed deadline with its filing at its
  next admission whatever end is selected after it, and classifying the report first
  would file the one failure twice; so `activation_lapse` arises only where the site lapsed
  before the deal's own deadline or the deal accepted none. Unit
  (`domains/compute`'s `test_end_classification.py`): the three scenarios, the echo of the
  storefront's missed deadline and pending under a later one, the lapse of a deal with no
  deadline or before its deadline, pending after its unrecorded deadline (at it and
  before) and echoing it once recorded, an earlier lawful end echoed and a later one not,
  pending while a payment observation is awaited and with something available, a release failure with no classified lapse or one at another instant pending,
  and the phase under another cause stating no lapse; "A release fails at the site's
  claim" runs through `site_classification` with the first report's classification fed
  back by hand, so end service's own recording of the pair (`record_end`,
  `_validate_controlling`) is not run here — section 8's lane scenario runs it — passed.
  Library integration (`kit/deal-servicing`'s `test_deadline_barrier.py`):
  `payment_unobserved` with no observation, then at and after a recorded one, and for a
  once-only deal and one with no projection — passed. Neither storefront's call is
  exercised by a test of its own; their suites pass. `change-workflow run test-before`
  failed the classifier file at `a3febb9dd` as it was collected, on the `ClassifiedEnd`
  import.
  Correction (made in section 8, outside its plan): a lapse whose instant is the deal's
  own deadline is now the seller's `activation_lapse`, not pending; only a lapse after
  the deadline waits for it (`deadline < event.effective_at` in `_activation_end`).
  Pending at the tie, it never resolved: end service counts a deadline missed only after
  its instant (`admit`, `now > record.deadline`), and once the pending report is the
  selected end at that instant, `admit` answers `ended` without recording the missed
  deadline, so the report waited for ever and nothing was filed. The tie is what lane
  time makes of every lease starting after its commit (both deadlines run from the
  agreed start on one clock), and of a lease approved and committed in the same second.
  Unit (`test_end_classification.py`): a lapse at the deadline is the seller's, one a
  second or more after it pending — passed (41). Application integration in the VM
  storefront (`test_lifecycle_failures.py`,
  `test_a_lapse_at_the_deals_own_deadline_is_its_one_end_and_is_filed_once`, over the
  payment-settlement harness, whose option now takes a `delivery_deadline_seconds`;
  settled through the buyer's typed client, the report pushed through the lifecycle's
  ingress rather than its route and `admit` called directly, as the file's other test
  does):
  an undelivered once-only deal's lapse report at its own deadline, pushed through the
  lifecycle's ingress, is its end classified `activation_lapse` with one filing intent,
  and `admit` past the deadline answers `ended` at the deadline with no second request
  or filing — passed. `change-workflow run test-before --at b619f2f2c` failed it only on
  the harness's new argument, so the stuck state before the fix was read from the
  journal's code, not shown failing; section 8's lane scenario shows the fixed path end
  to end. A deal that is not once-only, whose lapse at its deadline waits for a
  payment observation, is shown resolving by no test. That lane scenario runs the
  lapse report alone, on a direct
  release: end service's recording of the pair a release failure adds (`record_end`,
  `_validate_controlling`) is still run by no test above unit level.
- [x] 5.4 Verification point: `make -C domains/compute/delivery test`, `make -C
  kit/capacity-publication test` and `make -C domains/compute test` pass (unit, library
  integration). End-to-end: `e2e_vm_payment_deal`, `e2e_vm_payment_purchase`,
  `e2e_vm_recurring_purchase`, `e2e_bare_metal_payment_deal` and
  `e2e_bare_metal_recurring_purchase` commit the accepted deadline (the lanes' clauses state
  300 seconds, below every default); section 8's scenario covers the lapse's
  classification.
  Done: `make -C domains/compute/delivery test` (147 passed), `make -C
  kit/capacity-publication test` (138 passed), `make -C domains/compute test` (40 passed),
  `make -C kit/deal-servicing test` (150 passed) and `make -C core/storefront test` (255
  passed); `change-workflow run pre-commit` passed every suite (`make test`). End-to-end:
  the scenarios are as planned, and no lane ran in this session; validation's pipeline run
  is their evidence.
  Fix (triage of implementation review 26, 26 F1, the owner's decision A, recorded under
  D5): a site report timed before the storefront's recorded missed deadline echoes it, and
  an echo is never the deal's end. `_activation_end` echoes a recorded `delivery_deadline`
  end whatever the order of the instants; `kit/deal-servicing`'s journal admits that end
  as a controlling end later than the report it controls (`_validate_controlling`, its
  own missed deadline only), and `selected_end` is the earliest request naming no
  controlling end. The deal-lifecycle delta modifies "End service keeps the earliest final
  request" and adds the skew scenario to the lapse's classification. Unit
  (`test_end_classification.py`, `test_a_missed_deadline_recorded_at_a_later_instant_is_echoed`,
  replacing the pending one): passed, 41.
  Fix (26 F3): the paths the notes above left unproven above unit level now have tests
  over a real journal. Library integration (`kit/deal-servicing`'s new
  `test_echo_selection.py`): the skewed echo of the missed deadline is admitted, the
  deal's end stays the deadline, one filing, and `admit` answers at the deadline; a report
  earlier than a controlling end other than the missed deadline is still refused, with
  nothing written; a direct release failure's pair through `DeliveryIngress.site_report`
  is one end, the lapse, with one filing, though the failure's reference sorts first —
  `make -C kit/deal-servicing test`, 154 passed. Application integration in the VM
  storefront (`test_lifecycle_failures.py`):
  `test_a_recurring_deals_lapse_waits_for_a_payment_observation_then_is_the_sellers_lapse`
  (a recurring deal's lapse, pushed through the lifecycle's ingress, is pending with no
  filing; one deal-servicing cycle through the typed admin client records the payment
  observation and its site-report correction resolves it to `activation_lapse` with one
  filing) and `test_a_direct_release_failure_and_its_lapse_are_one_end_filed_once`; in the
  bare-metal storefront (`test_lifecycle_ends.py`),
  `test_an_activation_lapse_and_its_release_failure_from_one_site_transaction_are_one_end`,
  through the app's route and so its own caller of the classifier — the VM storefront's
  integration suite 725 passed and unit 1173 passed, the bare-metal suite 768 passed.
  `change-workflow run test-before --at c545a2ee7` (`TEST_BEFORE_DIST=dist-ci-kits` for
  the storefronts) failed the skewed echo and the pair in `test_echo_selection.py` and the
  bare-metal pair (the old journal selected the failure, sorting first), and passed the
  refusal and both VM tests there: those prove behaviour the round already had, unproven
  until now.
  The fresh-context check of these fixes found, and this round fixed: the permanent
  "The recorded end retains cause and source" still exposing the earliest request's
  attribution, now modified in the delta beside a scenario of an echo sharing its
  controlling end's instant; the design's claim that the selection rule changes no
  other deal, corrected under D5 (an echo at its controlling end's instant whose source
  sorts first, as a release failure's beside its lapse, now attributes the end to the
  controlling one, the instant unchanged), and deal-lifecycle's companion section "One
  end instant, transactional admission" added to 9.9's D5 line; and the compute delivery
  path's own end hand-off (`domains/compute/delivery/src/compute_delivery/path.py`) still
  taking the first request rather than `selected_end` — `make -C
  domains/compute/delivery test`, 147 passed, `domains/compute`'s suite 41 passed.
  Declined: the `no_deal` answer named as a constant in the VM storefront and a literal
  in bare metal, and absent from `LEASE_ENDED_CALLBACK`, whose consumer reads only an
  `unsupported` answer; a weaker either-state assertion in the recurring test's
  precondition. Not verified, and left as found: the VM route's outer `KeyError` still
  answers 404 should `site_report` itself raise one for a deal with a hold and no
  servicing record.
  The round's fixes (26 F1–F3, 27 V1, 28 O1) passed `change-workflow run pre-commit`:
  "after-functional-change … passed", "pre-commit-functional … passed" (check-packaging,
  and `make test`, every suite, in 610s) and "pre-commit … passed", every check of the
  change passing.
  Fix (28 O1): the delivery wheel's eight `dev` dependencies, all for
  `test_commit_clocks.py` and none the wheel's own, each carry a comment naming what that
  test uses it for (`domains/compute/delivery/pyproject.toml`); the diagram is task 9.9's.

Handoff (section 5):
- A site report's instant is on the site's clock and the storefront's ends on its own, and
  the journal orders ends by those numbers together (`requests`); the deal's end is the
  earliest request naming no controlling end (`selected_end`), so a skewed echo never
  displaces the end it echoes (D5).
- A report naming the activation phase with something available stays pending: the
  storefront recorded availability the site never saw activated, which D5 does not
  classify.
- `Rig.another_deal` is how a test drives a second deal: the rig's payment adapter is bound
  to one negotiation id, and a deal driven under another fails its commitment evidence.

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
  rule; `PoolDeliveryDeadline(seconds, capped)` carries a candidate's pool value and applies
  it through `cap(configured)`, telling `capped` the configured and published values when it
  lowered a clause's. `ClausePublication.publish` builds one per clause (the pool's value
  only for a compute composition) whose `capped` reports through `diagnose`, once the
  clause's option is built, with code `delivery_deadline_capped_by_pool`, the mechanism,
  `configured_seconds` and `published_seconds`; the storefronts' report recorders add the site and pool, so the
  entry names neither itself (a `site_id` key would collide with theirs). The recurring
  path passes it to `derive_rate_preset` as `pool_deadline`, which caps its helper's
  pricing; the once path hands it to the option builder as the `pool_delivery_deadline`
  resource, and the payments builder resolves its clause's own deadline through it. The
  form differs from the plan's "receive the resolved value": only a clause's mechanism
  reads its clause's input, so the builder is handed the rule to resolve its own value
  through rather than a value publication could not compute. `derive_rate_preset`'s
  callers (the payments fixtures and examples, the deal-servicing example, the tests) pass
  `PoolDeliveryDeadline(n)`. Unit (`kit/settlement-runtime`'s `test_rate_publication.py`):
  the D7 table through `published_delivery_deadline`, malformed values refused, `cap`
  reporting only a lowered clause, the recurring path's option and report for each
  scenario, a stand-in builder resolving through the resource with the report, no report
  for an option refused after its cap, and a non-compute composition handing the builder
  no pool value — passed. Unit (`kit/arkhai-payments`'s `test_settlement_config.py`): the
  real builder's published deadline for each row of the table, its cap told to a
  test-local callback, and its clause's own with no resource — passed. Storefront
  integration (the VM storefront's `test_publication_loop.py`, its publication cycle in
  process with a pool port of 900 seconds and clauses configuring 1200): the once option,
  through the payments builder, and both recurring ones, through the preset helper,
  publish 900, and the cycle's report holds three `delivery_deadline_capped_by_pool`
  entries with the configured and published values under the candidate's site and pool —
  passed. The VM and bare-metal composition tests now read the resource's `seconds`.
  Not done, for the round's review: on the paths that only log a diagnostic (the VM
  stored-listing rebuild, `derive_listing` with no recorder) the cap's detail names
  neither site nor pool, which `publish` does not know.
- [x] 6.2 The once path refuses an option whose dispute window cannot cover the published
  deadline plus the authority's minimum as one clause, with
  `dispute_window_before_delivery_deadline` through `diagnose`, instead of raising out of
  `validate_terms` (`kit/deal-lifecycle`'s `terms.py`) into a `payload_unbuildable` refusal
  of the whole candidate (`kit/capacity-publication/src/market_capacity_publication/cycle.py`).
  Verify with a library-integration test that the candidate's other mechanisms' options
  still publish and the cycle's `PublicationCycleReport` records the refusal ("A once-only
  option's window cannot cover the pool's deadline"; "The dispute window ends before the
  deadline can be filed on" on both paths).
  Done. `validate_terms` raises `DisputeWindowBeforeDeadline`, a `ValueError`, where a
  compute option's window is short of its deadline plus the authority's minimum, keeping
  its message, which the VM buyer prints; any other short window raises a plain
  `ValueError`. `ClausePublication.publish` catches it from the option builder and reports
  `dispute_window_before_delivery_deadline` with the detail the recurring path gives
  (`DISPUTE_WINDOW_BEFORE_DELIVERY_DEADLINE`, now shared), returning nothing for that
  clause. Unit (`kit/deal-lifecycle`'s `test_terms.py`): the typed refusal for a compute
  deadline the window misses, a plain one without a deadline or for a non-compute option —
  passed. Unit (`kit/settlement-runtime`): the once path's refusal reported for its clause
  alone, and the recurring path refusing a 4000-second window under a 7200-second pool
  deadline it covers under the clause's 1200 — passed. Unit (`kit/arkhai-payments`): a
  once clause stating none under a 7200-second pool with a 3600-second window raises the
  typed refusal — passed. Storefront integration (the VM storefront's
  `test_publication_loop.py`, its publication cycle in process with a pool port of 3000
  seconds): the once and on-demand clauses with 3000-second windows are each omitted with
  `dispute_window_before_delivery_deadline` in the cycle's report, while the Alkahest and
  spot options publish on the same listing and nothing is `payload_unbuildable` — passed.
- [x] 6.3 Verification point: `make -C kit/settlement-runtime test`, `make -C
  kit/arkhai-payments test`, `make -C kit/deal-lifecycle test` and `make -C
  kit/capacity-publication test` pass (unit, library integration). End-to-end: none
  until section 7 supplies the port; the lanes' publications are its evidence.
  Done: `make -C kit/settlement-runtime test` (320 passed), `make -C kit/arkhai-payments
  test` (363 passed), `make -C kit/deal-lifecycle test` (89 passed); `make -C
  kit/capacity-publication test` and both storefronts' suites ran in `change-workflow run
  pre-commit`'s `make test`, which rebuilds every wheel and environment first. Its first
  run failed one VM test unrelated to publication,
  `test_negotiate_controller.py::test_an_exact_retry_is_answered_from_the_recorded_round`
  (the client refused its own retry as changed content); it passed three times alone and
  in the next full run, so it is recorded as an intermittent failure, not investigated
  further. `kit/capacity-publication`'s `cycle.py` needed no change: the
  refusal no longer reaches it. End-to-end as planned: none until section 7.

Handoff (section 6):
- A composition supplies the pool's value through `delivery_deadline_for_pool`, which
  `ClausePublication.publish` reads once per clause; section 7 only has to make both
  compositions return the projected value, and to hold a pool whose value is unreadable
  before publication reaches the port.
- The cap's report reaches the cycle's report through each storefront's existing
  `publication_diagnostic`, which adds `site_id`, `pool_id` and `source`; an entry carrying
  either key itself would raise there.
- D7 says the payments builder receives the resolved value; it receives the pool's
  `PoolDeliveryDeadline` and resolves its clause's own through it (6.1's note), which the
  round's review may judge against D7's wording.
- A compute once option with no deadline whose window is short of the authority's minimum
  alone still raises a plain refusal, so its whole candidate is `payload_unbuildable`,
  while the recurring path refuses that option alone; D7 asks only for the deadline case.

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
  Done. `projected_delivery_deadline(pool)` in `site_declarations.py` returns the seconds
  or `None` when the metadata carries no `delivery_deadline_seconds`, and raises
  `UnreadableDeliveryDeadline` for anything else present; `read_site_declarations` reads it
  for every pool, marking one it cannot read unresolvable with
  `pool_delivery_deadline_unreadable`. Unit (`test_site_declarations.py`): a value,
  absence, and zero, a negative, a fraction, a whole float, a string, both booleans, null, a
  list and a mapping unreadable; an unreadable pool unresolvable beside resolved pools with
  and without a deadline, under a current and an older producer — passed.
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
  Done, by a different route from the plan's, for the round's review. The listing sources
  do not carry the value on their candidates: the VM create path builds its settlement
  resources from the listing request rather than the candidate, and a listing rebuilt from
  its stored record has none, while one reader at the port serves both storefronts on
  every path. `kit/capacity-publication`'s `SiteProjectionState`, which both storefronts'
  listing sources read, gains `pool_delivery_deadline(site_id, pool_id)`: the value from
  the site's held generation through `projected_delivery_deadline`, `None` for a pool that
  generation does not carry or no pool id, `CapacityBindingError` for a site holding no
  generation (unknown, not empty), and the reader's refusal for an unreadable value. Each
  storefront's runtime builds its settlement composition with `delivery_deadline_for_pool`
  calling that method (the VM `server.py` through `build_vm_settlement_composition`, the
  bare-metal `runtime.py` through `from_raw_config`); the port's signature is unchanged.
  The value is read when an option is derived, not from the generation that cleared the
  pool, so a poll landing between the two that makes it unreadable refuses that candidate
  as `payload_unbuildable` for one cycle rather than as the pool's hold. An unreadable value
  holds its pool through the existing rule: both listing sources read
  `read_site_declarations`, which now marks that pool unresolvable. Unit
  (`kit/capacity-publication`'s `test_site_projection_state.py`): the method over a polled
  state — a value, none, an absent pool, no pool id, the unreadable refusal, and the refusal
  for an unloaded and an unconfigured site — passed. Unit (bare metal
  `test_app_composition.py`): the runtime built from configuration hands its composition a
  port that asks the runtime's projection state — passed. Storefront
  integration, each storefront's publication cycle in process with the composition's port
  set to the harness's own projection state's method, listings read back through the
  app's typed client (VM `test_publication_loop.py`, bare metal
  `test_http_publication_rates.py`): a pool projecting 900 under clauses configuring 1200
  publishes 900 on all three payment options with three `delivery_deadline_capped_by_pool`
  entries under that pool; a pool projecting none publishes 1200 with none; on a first
  cycle, a pool projecting `"1800"` beside one projecting 900 publishes nothing, its
  report entries naming `pool_delivery_deadline_unreadable`, while the other publishes 900
  — passed. Holding a listing already published is the existing unresolvable-pool rule,
  which these tests do not repeat. The VM runtime's wiring in `server.py` is exercised by
  no test, and no lane can show either wiring: the lanes' pools project 1800 and 7200, above
  their clauses' 300, so an unwired port publishes the same terms.
  Not done, for the round's review: a VM listing a seller creates naming only a resource
  carries no pool id to the port, so it publishes its clause's deadline uncapped, though
  its source resolves to a pool whose deadline the site enforces at commit.
- [x] 7.3 Verification point: `make -C kit/resource-pools-contracts test`, `make -C
  domains/vms/storefront test` and `make -C domains/bare_metal/storefront test` pass (unit,
  library integration, application integration). End-to-end: `e2e_vm_payment_purchase`,
  `e2e_vm_recurring_purchase`, `e2e_bare_metal_payment_deal` and
  `e2e_bare_metal_recurring_purchase`, whose drivers assert the published deadline equals
  the lanes' 300 seconds, which D7 publishes as the clause's value under each pool's
  default; `e2e_compute_dynamic_listings`, `e2e_listing_shapes` and
  `e2e_bare_metal_publication` publish under the port.
  Done: `make -C kit/resource-pools-contracts test` (576 passed), `make -C
  kit/capacity-publication test` (139 passed); both storefronts' suites ran in
  `change-workflow run pre-commit`'s `make test`. End-to-end: as planned; no lane ran in this
  session, and validation's pipeline run is their evidence. The lanes' pools state no tag,
  so each projects its provider's default (VM 1800, bare metal 7200), above the lanes'
  clauses' 300, which publish uncapped.

Handoff (section 7):
- The pool's deadline reaches publication through `SiteProjectionState.pool_delivery_deadline`,
  not through candidates; a new derivation path needs nothing more than the composition it
  already uses, so long as it knows the listing's pool.
- No package's version is bumped by this change so far; `make check-repository`'s
  version-bump check passes against its base, and closeout's packaging checks judge it.
- A test composing its own settlement composition sets `delivery_deadline_for_pool` itself:
  the VM and bare-metal `recurring_world` take `projected`, a mapping of pool to the
  metadata value each projected pool carries, and then wire the port to the harness's
  projection state.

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
  Done: `save_bare_metal_settlement_evidence` takes a deal's commitment instant, where
  it is not paid through payments and none is recorded, from `injected_time.now()`.
  Application integration (`test_http_settlement.py`,
  `test_a_deal_not_paid_through_payments_commits_at_the_process_instant`, through the
  buyer's typed storefront client over the in-process app, under the suite's
  `injected_source` two minutes behind the wall clock): an Alkahest deal settled at a set
  instant records that instant as its commitment — passed; `change-workflow run
  test-before` failed it at `a3febb9dd` on the
  assertion, the database's wall clock 90 seconds off. `make -C
  domains/bare_metal/storefront test` (766 passed).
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
  Done, as `e2e-tests/tests/e2e/roles/scenarios/vms/test_vm_activation_lapse.py`, with its
  own resource, host and pool (`E2E_ACTIVATION_LAPSE_HOST`, `E2E_ACTIVATION_LAPSE_POOL_ID`
  in `host_registry.py`), its marker in `pyproject.toml`, and its place and ordering note
  in the VM lane's `E2E_MODULE`. The deal is the hosted `arkhai.payments.v1` deal of
  `payment_deal.py` through the typed clients, not a `market buy`, whose buy blocks on a
  delivery this scenario never makes; its Agreement starts a minute later, so the commit
  records its window and dispatches nothing, as the delivery-timing deal's does. Stages:
  01 the listing publishes the clause's 300 seconds, the commit carries them, and the
  lease view's `activation_deadline_utc` is exactly the Agreement start plus 300, the
  lease leased, unactivated, with no fulfillment and no `job_submitted`; 02 lane time a
  second short of that deadline and one stepped watchdog cycle leave the lease active
  with no report; 03 at the deadline one cycle releases it (nothing dispatched, so at
  once), the reservation released, and its one signed report, verified, states
  `activation_lapsed`, phase `activation`, claimed deadline and effective instant the
  deadline; 04, read once after that step, which relies on the lease lifecycle
  delivering a cycle's events before it answers (`lease_lifecycle.py`; a retry by the
  event delivery worker, not held, would satisfy the read too): exactly one storefront
  `capacity_released` stage event for
  the reservation, read page by page, then the buyer's lifecycle read: the exact report
  kept, the recorded end the lapse (`activation_lapsed`, source `lease_ended`) at the
  deadline, progress `released`, and one filing journaled, `pending`; 05 lane time a
  second past the deadline and a deal-servicing step leave that end and show the same
  filing with outcome `accepted`, the mediation double's answer as the storefront
  recorded it (the double itself is not read), and a second step changes nothing. Stages
  02, 03 and 05 are a blocked skip off injected lane time. Differs from the plan: the
  report is classified on receipt, not once the storefront's loops resume, since its
  instant is the deal's own deadline, which end service counts missed only after it;
  that needed the classifier fix recorded under 5.3, and the deal-servicing step is what
  sends the filing. Unit: `make -C e2e-tests test-unit` (1342
  passed, the lane-hold, cleanup-order and hold-call source checks among them; the plan's
  `make -C e2e-tests test` runs every scenario against no stack). System, the VM lane
  locally (`make -C e2e-tests test-e2e-vm E2E_MODULE=e2e_vm_activation_lapse
  E2E_VMS_PROJECT=edd-activation-lapse`, mock provisioning, lane time injected): 5 passed
  on the module as committed, after a first run failed stage 04 on the test decoding an
  already-decoded report body; the stack was taken down after each run. The other lane scenarios: every lease a VM or bare-metal lane
  module commits is activated before lane time passes its activation deadline — the
  delivery-timing deal is delivered at its start, the rate rows, watchdog cases and
  disputes set lane time ahead only after delivery or release, and the watchdog is held in
  every module and stepped only by expiry and release stages — so no other module leaves
  an unactivated lease past its deadline at a stepped cycle; validation's full-lane
  pipeline run is the evidence. `e2e-tests/README.md` and `TESTING.md`'s VM lane name the
  scenario.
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
  Done. "Pool definitions" states the tag: a number or `none`, nothing taking the
  provider's default (`vm.ansible` 1800, `bare_metal.ansible` 7200, none under a provider
  declaring none), what the resolved value bounds, refusal code
  `invalid_delivery_deadline`, and a recorded deadline not moving. "Leases the storefront
  has not delivered" states the site's reclaim (anchor, watchdog claim, guarded release,
  the `activation_lapsed` report, an earlier activation winning), the clock bound (the
  signing skew, 300 seconds by default, a delivery within it of the deadline on a lease
  starting after its commit the seller's risk), and keeps the manual procedure for a lease
  with a null `activation_deadline_utc`. The upgrade note is a bullet of "What the upgrade
  from v0.3.0 changes", the section every upgrade from the migration floor reads: leases
  committed before carry none, pools stating nothing resolve the default, a deal accepted
  above it is refused at commit and how to state the tag first, and the clock bound. Keys
  and values checked against the code: `activation_deadline_utc` on `LeaseView`, the
  providers' ids and defaults in each adapter's `bundle.py`, the refusal code, and the
  report's cause and phase as the lane read them. `make check-doc-citations
  CHANGE=enforce-delivery-deadlines-at-the-site` passed.
- [x] 8.4 Verification point: `make -C domains/bare_metal/storefront test`, `make -C
  e2e-tests test`, the VM lane's `e2e_vm_activation_lapse` run locally, and the citation
  check pass. End-to-end: `e2e_vm_activation_lapse` (added), and the full VM and
  bare-metal lanes, which every earlier section's behaviour runs under.
  Done: `make -C domains/bare_metal/storefront test` (766 passed), `make -C e2e-tests
  test-unit` (1342 passed; `make -C e2e-tests test` is every scenario, against no
  stack), `make -C domains/compute test` (41 passed), `make -C domains/vms/storefront
  test` (722 passed), the VM lane's `e2e_vm_activation_lapse` locally (5 passed), and
  `make check-doc-citations CHANGE=enforce-delivery-deadlines-at-the-site`;
  `change-workflow run pre-commit` passed every suite (`make test`). End-to-end as
  planned: `e2e_vm_activation_lapse`, the scenario of the change's premise, and the
  full VM and bare-metal lanes, which validation's pipeline run gathers; the local run
  shows the one module on a fresh stack, not its place among the lane's other modules.
  Fix (triage of implementation review 26, 27 V1, outside the plan): the pipeline's VM lane
  failed `e2e_vm_activation_lapse` test_04 because an earlier scenario released an
  administrator's reservation, the storefront answered its lease-end report 404 ("Unknown
  committed reservation"), and the site's report consumer parked the storefront's
  destination as one that takes no reports, so no later report was pushed, this lapse's
  included. Both storefronts now acknowledge a report of a reservation outside their deals
  with `{"status": "no_deal"}` and record nothing (`domains/vms/storefront/src/market_storefront/controllers/lease_reports.py`;
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/api.py`, `lease_ended`),
  as the VM capacity-released callback already treats such a reservation; the
  deal-lifecycle delta adds the requirement. The lane scenario runs one provisioning
  event-delivery cycle (`run_event_delivery_cycle`) before test_04 reads, rather than
  racing the worker's timer, and no longer says the watchdog cycle delivers the report.
  Application integration: `test_a_report_of_a_reservation_outside_any_deal_is_acknowledged_and_records_nothing`
  (VM, `test_lifecycle_ends.py`, which also refuses another site's peer) and
  `test_a_report_of_a_reservation_outside_every_deal_is_acknowledged_and_records_nothing`
  (bare metal, `test_lifecycle_ends.py`; the fresh-context check found the bare-metal
  route acknowledging before it checked the caller, so it now parses the report, refuses
  a path naming another reservation, and checks the reporting site's peer first, as the
  VM route does, and the test refuses another site's report with 403) — passed, and
  `change-workflow run test-before
  --at c545a2ee7` failed both there, on the 404. End-to-end: the corrected scenario has
  not run in this session; the fix commit's validation runs the VM lane.

Handoff (section 8):
- `check-leases` runs no event delivery: the provisioning service's worker pushes a
  cycle's reports and capacity-released callbacks on its own timer, which the lanes do
  not hold, so a scenario that reads either at the storefront first runs one cycle
  (`run_event_delivery_cycle`).
- A lane module cannot run twice on one stack: a listing's binding to its resource
  outlives the listing, so a rerun refuses at listing creation. Rerun on a fresh
  stack, `make -C e2e-tests test-e2e-vm E2E_MODULE=<marker>
  E2E_VMS_PROJECT=<project>`, about two minutes with the images cached.
- Declined from the fresh-context check, for the round's review: stage 01 restates
  most of `payment_deal.commit_hosted_deal`'s listing, negotiation and approval, which
  delivers to `active` and takes no Agreement start, rather than widening that helper
  every hosted VM scenario uses; `_dispatches` repeats `delivery_timing_deal.py`'s
  private helper. Pre-existing and recorded as an unowned gap in
  `openspec/changes/README.md`: the bare-metal storefront's `updated_at` stamps
  (`sqlite_client.py`) still read SQLite's `'now'`, under the same "One time source
  per process" rule.
- Once closeout bumps `arkhai-compute-provisioning-contracts`, raise `e2e-tests`'s floor
  on it: the harness reads `LeaseView.activation_deadline_utc`.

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
  Done as planned. The buyers' `arkhai-compute>=0.3.0` and the domains' `>=0.2.0` stay:
  they call none of the changed classification. `make check-version-bumps` passed
  (every version the change moves since `dev` moves one step).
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
  Done as planned. Every other package whose pin or floor moved was already bumped on
  `dev` past the version `marketplace-v0.4.0` recorded (`arkhai-core-buyer` 0.9.0,
  `arkhai-kit-config` 0.6.2, `arkhai-kit-contact-exchange` 0.6.0, `arkhai-vms-buyer`
  0.14.0, `arkhai-bare-metal-buyer` 0.10.0, both storefronts 0.31.0,
  `arkhai-compute-delivery` 0.3.0), so the changed metadata needs no bump of its own
  under "One bump per unit of work"; `arkhai-kit-arkhai-payments` owed one of its own
  for its source (below, "Outside the plan"). The other floors on the runtime
  (`domains/apicredits` `>=0.4.0`, its storefront and `kit/alkahest` `>=0.8.0`,
  `kit/contact-exchange-storefront` `>=0.8.1`) stay: none calls `derive_rate_preset` or
  the cap. `make check-version-bumps` passed.
- [x] 8a.3 Raise `arkhai-compute-delivery`'s floor on `arkhai-kit-deal-servicing`
  (`domains/compute/delivery/pyproject.toml`) from `>=0.4.0` to `>=0.5.0`, the version whose
  end selection excludes echoes, which the delivery path relies on.
  Done as planned, its comment naming that reliance beside the two it already named.
- [x] 8a.4 Relock every project whose declarations changed or that resolves a bumped
  package (`make lock`, narrowed with `PROJECTS` where that suffices), so each lock holds
  the bumped wheels.
  Done with `make lock` unnarrowed, run again after the bumps outside the plan: 35 locks
  changed, so narrowing saved nothing. Each lock's diff is the bumped versions and wheel
  paths (`arkhai-kit-settlement-runtime` 0.9.0 in 33, `arkhai-kit-arkhai-payments`
  0.10.0 in 16, `arkhai-compute` 0.4.0 in 12) and the moved specifiers; no other package
  moved.
- [x] 8a.5 Verification point: `make check-version-bumps`, `make check-packaging` (locks,
  environments, layers, scope, dependencies, kinds, release declaration) and `make
  check-release-versions` pass; the suites of every package whose declarations changed pass
  (`make -C domains/compute test`, `make -C kit/settlement-runtime test`, both storefronts',
  both buyers', `make -C domains/compute/delivery test`, and `kit/arkhai-payments`',
  `core/buyer`'s, `kit/config`'s and `kit/contact-exchange`'s); and `change-workflow run
  pre-commit enforce-delivery-deadlines-at-the-site` passes. End-to-end: none adds coverage;
  every VM, bare-metal and API-credits lane scenario installs the relocked wheels, so the
  full lanes the next validation gathers are its evidence.
  Done: `make check-version-bumps` passed; `make check-packaging` passed (locks,
  environments, layers, scope, dependencies, kinds, release declaration, time reads);
  `make check-release-versions` passed: no wheel the tree builds keeps a version
  `marketplace-v0.4.0` recorded with other bytes (it compares only recorded versions, so
  a bumped version passes it unread, and it cannot catch a bump too small for the edit,
  which is how `arkhai-kit-arkhai-payments` escaped it). The suites ran in `change-workflow run pre-commit`'s `make test`, which passed whole:
  `domains/compute` 41 passed, `kit/settlement-runtime` 320, `domains/vms/storefront`
  1173 and 725 in its two pytest runs, `domains/bare_metal/storefront` 768,
  `domains/vms/buyer` 349, `domains/bare_metal/buyer` 88, `domains/compute/delivery` 147,
  `kit/arkhai-payments` 363, `core/buyer` 182, `kit/config` 273, `kit/contact-exchange`
  146, and `kit/resource-pools` 147 for its floor outside the plan; the same counts on
  the run before those fixes and on the final tree. No code changed, so these show the
  relocked environments resolve and run, not new behaviour. `change-workflow run pre-commit
  enforce-delivery-deadlines-at-the-site` passed. End-to-end as planned: none adds
  coverage; the next validation's full VM, bare-metal and API-credits lanes run the
  relocked wheels.

Outside the plan (section 8a's fresh-context check; each confirmed against the code
before it was made):
- `arkhai-kit-arkhai-payments` 0.9.1 to 0.10.0. `dev` bumped it only a patch step from the
  0.9.0 `marketplace-v0.4.0` recorded, and this change edited its public
  `arkhai_payments_option_builder` incompatibly: it no longer reads
  `resources["delivery_deadline_seconds"]` as the published deadline and instead caps the
  clause's deadline at a typed `resources["pool_delivery_deadline"]`, so a caller still
  passing the old key publishes different terms with no error. 9.7's note counted it
  among packages already bumped far enough; it was not. Its exact pins `==0.9.1` move to
  `==0.10.0` (`domains/bare_metal/storefront`, `domains/bare_metal/buyer`), and
  `domains/vms/storefront`'s floor rises from `>=0.9.0` to `>=0.10.0`, since both
  storefronts publish through the cap. Its other consumers' floors stay. The API-credits
  storefront does build its option through the builder (`settlement_composition.py`,
  `build_option`), but passes neither `compute` nor `pool_delivery_deadline`, so 0.9.x and
  0.10.0 both publish the clause's own deadline for it. `domains/apicredits` and its
  buyer, `domains/compute/delivery`, `domains/vms/buyer`, `e2e-tests`,
  `kit/arkhai-mediation` and both lane doubles never reach the builder's deadline from
  production code.
- `kit/settlement-runtime`'s floor on `arkhai-kit-deal-lifecycle`, `>=0.1.0` to `>=0.6.0`:
  `rate_publication.py` imports `DisputeWindowBeforeDeadline`, which this change added
  under deal-lifecycle 0.6.0.
- `kit/resource-pools`' floor on `arkhai-kit-resource-pools-contracts`, `>=0.4.0` to
  `>=0.5.0`: `delivery_deadline.py` imports `NO_DELIVERY_DEADLINE` and
  `stated_delivery_deadline`, which this change added under contracts 0.5.0.
- A scan of every package whose source the change touched, for a floor below a name the
  change added that the package imports, found only those two floors. Every remaining
  floor below a touched package's current version was read: the provisioning adapters on
  `arkhai-kit-resource-pools`, `arkhai-core-storefront` on its contracts, and
  `arkhai-compute-delivery` and `arkhai-kit-arkhai-payments` on `arkhai-kit-deal-lifecycle`
  use nothing the change added there.
- `make check-version-bumps` passed after these too: `arkhai-kit-arkhai-payments` moves one
  step from `dev`.

Handoff (section 8a): closeout resumes at 9.3. 9.7's packaging run is owed again on the
bumped tree, and its note's version findings are met by this section, with the bump of
`arkhai-kit-arkhai-payments` it missed. No check catches a bump too small for its edit or a
floor below a name its consumer imports: they were found by reading each touched package's
diff against `dev` and the release record. Closeout edits no `pyproject.toml` or lock.

Implementation round fix (triage of review 44, F1; the owner chose the fix over deferral).
It concerns no section of the plan: the lease-ended callback had no typed operation on the
canonical storefront client since before this change, and the fix round's three new
callback tests had copied the raw `authenticated_request` call the production sender and
the older tests made
([`integration-tests.md`, "No raw calls: the typed client is the contract"](../../../docs/guidance/engineering/integration-tests.md#no-raw-calls-the-typed-client-is-the-contract)):
- `report_lease_ended(capacity_reservation_id, report, *, request_id, origin)` on both
  `StorefrontClient` and `SyncStorefrontClient` (`core/storefront-client`), modelled on
  `notify_capacity_released`: it owns the route, the `lease_ended` operation and resource,
  and sends the signed report's JSON object exactly as given. The client is a kit-layer
  package and imports nothing from the provisioning contracts, so it takes the report as
  its JSON object. Its README's `service` role line names the callback.
- The provisioning service's `LeaseEndReportDestination` sends through it; its request
  identity and park statuses are unchanged. The service's runnable lease-end example's
  scripted storefront answers the new method.
- Every happy-path call to the callback in the storefronts' integration tests goes through
  it: the VM `test_lifecycle_ends.py` (the site's signed push and retry, the double-dispatch
  case and the out-of-deal acknowledgement, with the stranger's 403 and the forged inner
  proof), and the bare-metal `test_lifecycle_ends.py` (`push`, the direct-release report),
  `test_lifecycle_dispatch.py` and `test_double_dispatch.py`. The `admin`-signed rows of both
  `test_administrator_reach.py` files stay raw: they are rejection-path tests of a role the
  typed client will not sign. `docs/attachments/vm-site-report/first_use.py` and the
  bare-metal `examples/lifecycle_first_use.py` still build the call raw; neither is an
  integration test.
- No version moves. `arkhai-core-storefront-client` is 0.31.0 on `dev`, a minor step past the
  0.30.0 `marketplace-v0.4.0` recorded, which admits new public API; this change had not
  touched it, and bumping an unreleased version again would move the provisioning service's
  `==0.31.0` pin for nothing ([`versioning.md`, "One bump per unit of work"](../../../docs/guidance/engineering/versioning.md#one-bump-per-unit-of-work)).
  The pin and the storefronts' `>=0.31.0` floors name the version that ships the method.
- Outside the finding: `.agents/workflow.toml`'s `[workflow] version` widens from
  `">=0.1, <0.2"` to `">=0.2, <0.3"`, on the owner's word. The change workflow moved to 0.2.0
  during this triage, and every repository now updates its accepted range. The
  orchestrating session made the edit, since the file is protected, and this commit
  carries it. The 0.2.0 pre-commit's citations check then refused two citations of
  `market_storefront/listing_service.py` (design.md, and task 7.2 here). The file lives
  under `market_storefront/services/`, so both now cite that path.

Evidence: `core/storefront-client`'s suite (unit) passed, 120, with the new
`test_lease_end_report_sync_async_contract_sends_the_report_as_signed`; `change-workflow
run test-before` ran that file at `bf4f58f42` and the new test failed there
(`AttributeError: ... no attribute 'report_lease_ended'`), the other three passing. With
the client's wheel rebuilt and the three projects reinstalled: the VM storefront's
`test_lifecycle_ends.py` (application integration) 5 passed; the bare-metal storefront's
`test_lifecycle_ends.py`, `test_lifecycle_dispatch.py` and `test_double_dispatch.py`
(application integration) 29 passed; the provisioning service's `test_lease_end_reports.py`
and `test_double_dispatch.py` (application integration) 53 passed; `make
first-use-lease-end` ran and printed every property true. End-to-end:
`e2e_vm_activation_lapse` drives the production sender's report delivery live; the fix
commit's validation runs it. The fresh-context check found the service's lease-end example
broken by the sender's new call (its scripted storefront had only `authenticated_request`),
an overclaim in the new docstring (the storefront verifies the site's proof only before it
records against a deal, not for a `no_deal` answer) and a stray blank line; all three were
fixed. It found no other happy-path raw call to the callback in the integration tests, and
confirmed that no version, pin or floor needs to move. `change-workflow run pre-commit
enforce-delivery-deadlines-at-the-site` passed on this tree, `make test` included.

## 9. Closeout

Order note (closeout, 2026-12-01): 9.7's checks ran before 9.3–9.6 so that a return to
implementation would come before closeout wrote any permanent document. 9.7 found
version bumps owed (its note), and the change returned to implementation with 9.3–9.12
open.

- [x] 9.1 Comment hygiene: run `make check-comment-hygiene`; any finding, or a comment the
  change added that names the change, a task or a review, returns the change to
  implementation.
  Done: `make check-comment-hygiene` passed (no change ids, task numbers or change names
  outside `openspec/`). The comments and docstrings the change added
  (`git diff origin/dev...HEAD`) were read for history wording and for references to a
  review, migration or change: none. A comment on a lease "committed before the site
  recorded deadlines" describes rows a 0.4.0 database holds; "now" in
  `test_vm_activation_lapse.py`'s stage 05 docstring is the scenario's own sequence.
- [x] 9.2 Import placement: check the imports the change added against the engineering
  guidance's "Imports go at module level"; one that should move returns the change to
  implementation.
  Done: the change adds no import below module level. The added Python lines hold no
  indented `import` or `from … import`.
- [ ] 9.3 Documentation compliance: re-check D1–D9 against `openspec/README.md`,
  "Documentation placement", and `AGENTS.md`'s placement table, and confirm each permanent
  document written describes the current state with no wording relative to the change.
- [ ] 9.4 Narrative compression: shorten completed-task notes to final behaviour, material
  validation evidence, deferred work and destinations, moving any rationale into
  `design.md` first.
- [ ] 9.5 Roadmap currency: in `docs/development/ROADMAP.md`, Goal 8, update the gap row
  "No site enforces a delivery deadline" to its closed state and the accepted limitations'
  sentences on the delivery deadline (the site's deadline runs from its own commit; the
  published term is the clause's capped at the pool's; a lease whose deal accepted no
  deadline in a pool that states none has none), and name the update in the
  design-promotion record.
- [ ] 9.6 Campaign index currency: update this change's row in `openspec/changes/README.md`
  (status, notes, deliverable) and its campaign's graph; run `make check-change-index`;
  name the update in the design-promotion record.
- [ ] 9.7 Packaging: run `make check-packaging`, then `make check-architecture-change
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
- [ ] 9.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios that exercise the change — `e2e_vm_activation_lapse`
  and those named on sections 2–7's `End-to-end:` lines — from that validation's record
  (`openspec/README.md`, "End-to-end pipeline").
- [ ] 9.9 Promotion: write the permanent documents and complete the design-promotion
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
- [ ] 9.10 Guidance placement: read the guidance the change added — the exception row in
  the new `exceptions.md` in `openspec/specs/site-capacity/` — against the layer test and exception
  placement; run `make check-guidance`.
- [ ] 9.11 Documentation citations: run `make check-doc-citations
  CHANGE=enforce-delivery-deadlines-at-the-site` and resolve every match; then
  `change-workflow openspec validate enforce-delivery-deadlines-at-the-site --strict`.
- [ ] 9.12 Archival: `change-workflow openspec archive enforce-delivery-deadlines-at-the-site
  -y`, merging the deltas into the seven capabilities' `spec.md`.
