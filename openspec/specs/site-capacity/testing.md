---
tags: [repository, testing]
---

# Testing site capacity

Where each layer's tests prove the usable-host rule, which governs this capability's
admission and offered read, and the activation deadline with the expiry claim, which
govern how a lease that is never activated is reclaimed, each at the lowest level that
can ([`test-levels.md`](../../../docs/guidance/engineering/test-levels.md)).

## Host Requirement Enforcement

The usable-host rule — where the pool is backed and its provider needs a host, a
declaration is offered only when it names a host the composition reports taking
new delivery — is rechecked at each layer, and each layer proves its own check. Below the
provisioning service a "disabled" or "unregistered" host is an id a fake
`DeliverableHosts` report leaves out, one case to the layer; that the host
authority leaves both out is proved where it lives.

- `kit/site` unit tests own `declaration_has_usable_host`
  (`kit/site/tests/unit/test_deliverable_hosts.py`): a host in the report, a host
  absent from it, no host named, an empty report, an unbacked pool, a pool needing no
  host, and named hosts usable with no report.
- `kit/resource-pools` unit tests own `pool_needs_host`: no requirement supplied, a
  declared need, a provider the requirement does not name, a value that is not a
  `bool`.
- `kit/resource-pools` library integration tests own the reader of pool facts
  (`kit/resource-pools/tests/integration/test_pool_facts.py`): a provider needing a
  host, no requirement supplied, a provider the requirement does not name or says
  needs no host, a missing pool with and without a requirement, a disabled pool, a
  pool declaring no mode, an unreadable deliverable declaration, and a read seeing
  the caller's own uncommitted write.
- The provisioning service's unit tests own the reader's conformance to the port
  (`provisioning/compute/service/tests/unit/test_authority_composition.py`): every
  member of `PoolFacts` is a field of `StoredPoolFacts`, and `ResourcePoolFacts`'
  read takes the port's parameters, so a fact added to the port alone fails there.
- Each authority's boundary test holds the edge away:
  `kit/site/tests/unit/test_import_boundaries.py` forbids both pool distributions in
  `kit/site`, and `kit/resource-pools/tests/unit/test_import_boundaries.py` forbids
  `market_site` in the pool authority, each walking every import form.
- `kit/fulfillment` unit tests own the provider declaration, including a
  registry that refuses a provider declaring none.
- `kit/site` library integration tests own admission and the offered read, against
  their own reader double (`kit/site/tests/pool_facts_double.py`), which states each
  pool's `needs_host` and records each read and its session; no permissive reader
  exists outside the tests:
  - registration naming a missing pool refused, and a declaration moved into one
    left unchanged with the capacity version;
  - the offered read meeting a missing pool judged as a backed pool needing a host,
    with and without a report, and admission refusing it;
  - each pool read once per decision, in the decision's session, and a declaration
    recording no pool reported not offered with no read for it;
  - probe, reserve, and resize refusing a declaration with no usable host, with
    fall-through to one that has one, and matching it again once its host
    returns to the report;
  - the rebind recheck refusing such a destination with the debit and the
    capacity version unchanged;
  - no refusal where no pool needs a host, and named hosts usable with no report;
  - one report read per decision, in the decision's own session, none where no
    pool needs a host, and, on a
    file-backed database, a write from another connection held off for the
    whole decision;
  - the offered read and the snapshot reporting a declaration with no usable
    host not enabled, an unbacked pool's or a pool delivering no mode keeping
    its own `enabled`, the operator's listing keeping the stored `enabled`, and
    the capacity version unchanged.
- `kit/site` unit tests own the projections' input: both are built from the
  offered read, and the capacity-bucket projection's revision and digest
  advance when only offered state changes.
- `kit/fulfillment` library integration tests own placement:
  - exclusion before policy, rebind, cursor, or assignment, on both the
    automatic and the constrained path;
  - a pool-scoped hold whose own backing lost its host re-placed elsewhere, or
    refused with no other candidate;
  - an existing assignment on a disabled host returned unchanged, and refusal
    of an existing assignment that records no host;
  - one report read per scheduling transaction, in its session, and none with
    no requirement.
- Provisioning library integration tests own the host authority's report: a
  disabled host leaves it and returns on enable, an unregistered id is never in
  it, and it reads the caller's own uncommitted disable.
- Provisioning unit tests own composition: refusal of a requirement that
  disagrees with the registered providers; the ledger and the scheduling unit
  of work receiving the host authority as the same report; the ledger holding the
  container's one `ResourcePoolFacts`, carrying the merged requirement the scheduler
  applies; and a declaration
  handed in not enabled projecting not enabled, with its bare-metal view
  unavailable.
- The API-credit service's unit tests own its composition: its ledger's reader is a
  `ResourcePoolFacts` carrying no requirement
  (`domains/apicredits/service/tests/unit/test_composition.py`).
- Provisioning integration tests prove the deployed surface through the typed
  clients:
  - admission and scheduling refusals with the executor boundary asserted
    never reached;
  - a host disabled through the family client making probe and reserve answer
    no capacity and a constrained schedule answer `no_eligible_resource`,
    projecting the declaration not enabled in the resource-pool projection, its
    bare-metal view unavailable, leaving it out of the capacity buckets and the
    snapshot, keeping the operator's listing, and leaving the capacity version
    unchanged, each restored on enable; an unregistered host likewise until it
    is registered; an unbacked pool's declaration unaffected; and an existing
    assignment on a disabled host returned by a retry, its create waiting at
    dispatch until the host is enabled;
  - dispatch to an unregistered host failing before any playbook, even after a
    host definitions document naming the host was submitted and refused.
- End to end, `e2e_bare_metal_publication`'s host stages prove the storefront
  half: disabling the advertised resource's host closes its listing as a
  withdrawn source after one site-projection and one publication cycle, and
  enabling it reopens the same listing id. Every lane registers each host a
  backed declaration names before declaring it, through the shared
  `register_e2e_host` helper.

## Activation deadline and the expiry claim

The deadline is recorded, bounded and claimed by the site, so its rules are proven in
`kit/site`'s library integration suite over a real ledger, against the reader double,
whose `PoolRecord` states each pool's resolved `delivery_deadline_seconds`, none by
default. The layers above prove only what they add.

- `kit/site` library integration tests own the commit's deadline
  (`kit/site/tests/integration/test_ledger.py`): each scenario of
  [the commit's requirement](spec.md#requirement-commit-records-an-activation-deadline-on-the-sites-own-clock)
  — the anchor at the commit and at a later lease start, the pool's value filling a
  commit that carries none, a pool resolving none, a quota commit naming no lease end,
  a pool lengthened or shortened after acceptance, the ceiling's refusal with nothing
  written — a lease with no negotiated start, activation, truncation and a rebinding to
  another pool's bucket each leaving the deadline, a repeated commit returning the
  recorded deadline without reading the pool after a pool change and a clock step, a
  deadline past what the site can record refused as a conflict, and the pool read made
  while no other connection to the database file can begin writing.
- `kit/site` library integration tests through the typed client under the admission
  core own the commit route (`kit/site/tests/integration/test_capacity_routes.py`): the
  ceiling's refusal answering 409 with the reservation `reserved` and no deadline,
  malformed deadlines answering 422, and the verified answer carrying
  `activation_deadline_utc`. The provisioning client's unit tests
  (`provisioning/compute/client/tests/unit/test_site.py`) own its pass-through: the
  accepted deadline sent, and the reservation returned as the site answered it.
- `kit/site` library integration tests own the due read and the claim
  (`kit/site/tests/integration/test_lease_due_claim.py`), over one ledger, as the
  provisioning service composes one, on a file its chain built, with the event recorder
  and a recording release guard: a lease due at exactly its deadline and not a second
  before; an activated lease and one with no deadline due only at their end; an
  overlapping reserve refused while a lease past its deadline is unreleased; and, for
  each of the three transitions out of `leased` through `LedgerSiteAuthority`, in both
  orders, activation before the claim refusing it with nothing written, no report, no
  event and no guard call, the claim before activation leaving activation refused with
  one lapse report, a truncation between the read and the claim refusing it, a
  transition without observed values proceeding on state alone, and an activation
  arriving while the claim is paused inside the ledger's serialization waiting for it
  and being refused, each step signalled by an event and every wait bounded.
- `kit/site` library integration tests own the reports a failure records
  (`kit/site/tests/integration/test_ledger_events.py`): a direct release failure at the
  activation deadline, and one at a lease's end, recording the end report and then the
  failure's under `release_failed` in one transaction; a repeated failure refused with
  no further report; a failure after entering `releasing` recording only its own; a
  failing recorder rolling both back.
- `kit/site` unit tests own the projection's allowlist
  (`kit/site/tests/unit/test_projections.py`): `delivery_deadline_seconds` passes it,
  and a change to it alone advances the revision and digest.
- Each hosting service's migration chain test owns the column: a lease migrated from a
  `marketplace-v0.4.0` database carries no deadline
  (`provisioning/compute/service/tests/integration/test_migration_chain.py`;
  `domains/apicredits/service/tests/integration/test_migrations.py`).
- The lease lifecycle's library integration tests own acting on the claim
  (`provisioning/compute/tests/integration/test_release.py`), over the real ledger,
  release executor and status port.
- The delivery path's library integration tests own the two anchors under clock
  doubles (`domains/compute/delivery/tests/integration/test_commit_clocks.py`): the
  path commits through the production aggregate and site clients over an in-memory
  transport to `kit/site`'s capacity handlers over a real ledger, the storefront and the
  site reading clocks set apart by offsets either way. With the start passed at
  commit, the site's deadline falls after the delivery record's in real time for every
  offset; with a future start, it falls before the record's by exactly the site's
  lead, and after it when the site's clock is behind. The delivery path's `dev`
  dependency group carries `kit/site` and the distributions this test imports, none of
  them the wheel's own.
