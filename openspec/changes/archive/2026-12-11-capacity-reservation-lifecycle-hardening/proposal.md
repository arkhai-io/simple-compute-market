## Disposition (2026-12-11)

Archived as superseded in part, without implementation, in a documentation pass, with `--skip-specs`. This change was never designed with the owner, planned or built: it has no branch, review, workflow log or validation record. Below this section is the proposal as written on 2026-08-06 and last amended on 2026-10-27, kept as history. Where it describes the code, this section is the current account.

**Reserve replay is delivered.** The first of the three defects is gone in both services that host the site ledger, compute provisioning and the API-credit service. `unify-compute-delivery-path` (archived 2026-11-07, its decision D6) keyed a reserve by a placement key naming the deal and the placement, and `redesign-authenticated-requests` (archived 2026-11-30, its decision D32) made `placement_key` a required top-level field of every reserve. An exact replay under a recorded key returns the recorded reservation in whatever state it has reached and admits nothing, and a replay that changes the claim, offering mode or lease window is refused with nothing written (`openspec/specs/site-capacity/spec.md`, "Reservation lifecycle" and "Reserve replay is keyed by the deal's placement"). The storefront's side, adopting a live hold and never replacing a lost acknowledgement with a fresh reservation, is `openspec/specs/compute-delivery/spec.md`'s "A live acceptance hold is adopted". The design built differs from the one proposed here: the key names a placement, it is not a negotiation identity beside `escrow_uid`, and `escrow_uid` is bookkeeping. `marketplace-v0.4.0` carries the first form, an optional key inside `deal_ref`, which the VM hold and compute delivery send and the API-credit hold and issuance do not.

**The due-hold index passes to `offer-paid-capacity-holds`.** That change was named `billable-capacity-reservations` when the text below this section was written. Selecting due holds in the database rather than loading every uncommitted hold that carries a TTL matters only where holds are placed, and the shipped default places none: the VM and API-credit storefronts ship `capacity.hold_ttl_seconds = 0`, the bare-metal storefront places no hold, and a settlement or issuance reserve carries no TTL. So the index goes with the work that puts holds back into a default deployment, with the questions this proposal left open: whether lazy expiry narrows once the query is bounded, whether a hold past its expiry that no sweep has claimed is still committable, and whether the site bounds the hold duration it is sent.

**Retention and the reads that grow with history are one unowned row.** It is under "Lesser goal — POOLS capacity and fulfillment foundation" in `openspec/changes/README.md`, since none of it is needed for capacity exclusivity to be compensated. The row holds:

- retention of terminal reservations, with the two questions this proposal did not see: a reservation is referenced by rows that are never pruned or are kept without limit by default (the settlement record and provisioned resources of `kit/fulfillment`, the site's lease-ended events, the provisioning service's lease-end reports), and a pruned reservation no longer answers a replay under its placement key;
- the reads proportional to every reservation a site has ever recorded: the unfiltered reservation list read on every VM deal end and by the provisioning service's lease list, and the site's `escrow_uid` filter, applied after loading every row;
- the API-credit service's held-quantity sum, which loads a permanent row for every issuance on each projection read, probe and reserve;
- the lease watchdog's due read, `list_lease_due`, which loads every lease and compares instants in the application;
- `capacity_events`, which nothing prunes;
- the `escrow_uid` column's name, which this proposal took from `resolve-compute-family-findings`: bare metal stores its settlement reference there, API credits a fulfillment identity, and VM sends none. Release by escrow, handed over with it, no longer exists.

**The delta is not merged.** Its four requirements are ADDED. "Pre-settlement reservation idempotency" and "Reservation replay compares normalized requests" duplicate and contradict the permanent "Reservation lifecycle" and "Reserve replay is keyed by the deal's placement", which state that a reserve is idempotent by its required placement key and not by `deal_ref`'s `escrow_uid`. "Bounded hold expiry evaluation" and "Terminal reservation retention" describe behaviour nothing built, so they are promoted nowhere; whichever change builds either writes its own requirement.

**No change waited on this one for anything it would have landed.** The goal's two other changes listed it under `Depends on`. Reserve replay exists, and an index is a performance property neither calls.

**What the text below says that does not hold.**

- "A hold exists for each accepted-but-unsettled deal": only where a seller sets a positive `capacity.hold_ttl_seconds`.
- "`_expire_stale_holds` runs ahead of every `probe`, `reserve`, `commit`, and `release`": it runs ahead of the declaration and projection reads, `probe`, `reserve`, settlement-resource assignment and resize, and in the watchdog's sweep; `commit` and `release` do not run it.
- "A string timestamp cannot be range-compared in the query": the ledger alone writes `hold_expires_at`, as an aware-UTC ISO string at `marketplace-v0.3.0`, at `marketplace-v0.4.0` and today, and such strings order lexically as instants.
- "The scan above degrades with it": the expiry scan selects uncommitted holds only, so terminal rows never enter it.
- "Sweep expiry on a schedule": only the compute provisioning service runs `CapacityReservationWatchdog`; the API-credit service expires holds lazily and before a quota commit.
- "Affected code": the ledger's schema is `kit/site/src/market_site/migrations.py`, composed by both hosting services' migration chains.

## Why

Three properties of the capacity reservation row hold up only at today's volume, where
a hold exists for each accepted-but-unsettled deal. All three were found during the
capacity-economics sweep (2026-08-06) and each is independently a defect.

**Holds placed during negotiation are not idempotent.** `reserve()` dedupes by
`deal_ref["escrow_uid"]`, and the requirement documenting that behavior explains it
closes the crash-retry double-reserve gap. But `_place_capacity_hold` passes
`deal_ref={"listing_id", "negotiation_id"}` and no `escrow_uid`, because no escrow
exists before settlement. The guard is skipped entirely, so a retried acceptance mints
a second reservation for the same negotiation. The protection the requirement describes
does not apply to the one caller that places holds.

**Expiry is a full scan on every ledger operation.** `_expire_stale_holds` runs ahead of
every `probe`, `reserve`, `commit`, and `release`; it loads every row in the `reserved`
state with a non-null `hold_expires_at`, then parses ISO-8601 strings and compares them
in Python. `state` is indexed, `hold_expires_at` is not, and a string timestamp cannot
be range-compared in the query, so the work is proportional to open holds on every
request.

**Terminal reservations accumulate without bound.** A released, expired, or failed
reservation stays forever. Nothing prunes or archives, so the table grows with total
historical deal volume rather than with live capacity, and the scan above degrades with
it.

## What Changes

- Accept a durable negotiation identity as an idempotency key for `reserve()`, so a
  hold placed before an escrow exists is deduplicated the same way one placed after is.
- Store the hold-expiry instant in a form the database can range-compare, and index it,
  so expiry selects due rows instead of loading all held ones.
- Sweep expiry on a schedule rather than in the path of every ledger operation, keeping
  a lazy check only where correctness depends on it.
- Add retention for terminal reservations, so the table's size tracks live capacity plus
  a bounded window rather than all history.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `site-capacity`: reservation idempotency covers a durable pre-settlement identity as
  well as an escrow identity; hold expiry is evaluated as a bounded query on a scheduled
  sweep rather than a full scan in every operation's path; terminal reservations are
  retained for a bounded window.

## Non-Goals

- Do not change what `reserve()` admits, how `_find_candidate` matches, or any
  dimension semantics.
- Do not change the reservation state vocabulary or the meaning of any state.
- Do not move where or when holds are placed — `negotiation-time-capacity-hold` owns
  that.
- Do not charge for held capacity — `billable-capacity-reservations` owns that.
- Do not remove the lazy expiry check where a correctness invariant depends on it; the
  goal is to stop it being an unbounded scan, not to delay expiry past the point where a
  stale hold could block an admission.
- Do not delete released reservations that a settlement record still references.

## Impact

- Affected code: `kit/site` (`ledger.py`'s `reserve`, `_expire_stale_holds`,
  `expire_due_holds`; `db.py`'s reservation columns and indexes),
  `provisioning/compute`'s `CapacityReservationWatchdog`, and the storefront's
  `_place_capacity_hold` where it supplies the idempotency key.
- Affected data: a migration to store hold expiry comparably and index it. Existing rows
  carry ISO strings and must be converted, not reinterpreted in place.
- Affected tests: `kit/site` ledger suites, watchdog tests, migration validation.
- Not affected: admission semantics, scheduling, fulfillment, settlement.

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md` — re-confirm at implementation time; the
      capacity-reservation section describes the lifecycle, not its indexing.
- [x] Existing subsystem specification — `openspec/specs/site-capacity/spec.md`.
- [ ] New subsystem specification — none.

### Knowledge to promote

- Reservation idempotency covers a pre-settlement negotiation identity as well as an
  escrow identity — `openspec/specs/site-capacity/spec.md`, extending the existing
  "Reservation lifecycle" requirement.
- Hold expiry is a bounded, scheduled sweep and terminal reservations are retained for a
  bounded window — same capability.

## Dependencies and Related Changes

- Prerequisite for `negotiation-time-capacity-hold`, which raises hold volume from
  accepted deals to committed negotiations. Landing that change first would make all
  three defects worse at once.
- Independent of `billable-capacity-reservations`; either may land first.
- The idempotency defect is present today and worth fixing regardless of whether either
  of those changes proceeds.
- Takes, from `resolve-compute-family-findings`' design (2026-10-27, its decision D1), the
  rest of the ledger's escrow keying: release by escrow, reachable only from the VM
  storefront's failure actions when a context carries neither a reservation nor a
  negotiation identity, and the `escrow_uid` field the callers repurpose — bare metal
  stores its settlement reference there (a payment transaction or an introduction
  obligation), API credits a fulfillment identity, and VM sends none. Jobs already
  correlate on the capacity reservation.
- `resolve-compute-family-findings` removes the `provisioning` and `provisioning_failed`
  states and modifies the same "Reservation lifecycle" requirement's list of held states;
  whichever archives second rebases its delta on the other's.
