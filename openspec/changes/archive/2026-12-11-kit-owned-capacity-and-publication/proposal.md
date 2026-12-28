## Disposition (2026-12-11)

Archived as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review. Below this section is the proposal as written on 2026-08-06 and revised through 2026-09-26, annotated where it no longer holds.

**Delivered, and carried by marketplace 0.3.0 and 0.4.0.** `kit/capacity-publication` (`market_capacity_publication`) owns the storefront side of capacity and publication: the multi-site capacity source, the exact site projection, capacity-event reconciliation, registry publication, the recording of publication results, and close and reopen. The VM and API-credits storefronts compose its capacity runtime and its publication runtime and keep no copy of either.

**Bare metal's share was built by another change.** `bare-metal-publication-reads-pool-declarations`, which landed on 2026-09-25, put bare metal's publication on the kit's publication runtime and cycle driver and gave it its end-to-end lane. Bare metal composes the kit's publication runtime, projection state, and capacity effects over an aggregate capacity client it builds itself from the shared site client. It does not compose the kit's capacity runtime and runs no capacity-event poller.

**The requirement.** The delta as proposed, ADDED "Kit-owned capacity client and publication runtime", was never promoted. What was promoted, by hand on 2026-08-15, is `market-composition`'s "Kit-owned capacity and publication lifecycle": the kit's ownership, what a domain contributes, and the exact durable binding every effect reloads and compares. Two later changes rewrote it. `encapsulate-capacity-backing` (archived 2026-10-14) made the binding `PublicationBinding(site_id, offering_mode, source_id, backing)` on every candidate, built through the kit's one constructor, and sent every capacity effect through the kit's capacity effects. `activate-compute-leases-at-the-site` (archived 2026-11-06) added lease activation. Two parts of this change's subject are requirements of their own in `market-composition`: the proposed delta's rule that every domain is composed onto the kit and a domain lacking a concern gains it is "An extracted concern leaves no domain-local implementation", and per-site projection state, which the design left out of scope, is "Per-site projection state is kit-owned and held once per process", written by `share-site-projection-state` (archived 2026-10-19).

**The delta specification.** The ADDED delta is replaced by one MODIFIED "Kit-owned capacity and publication lifecycle", which restates the permanent requirement, title unchanged, with four corrections, and which the archive merges:

- the owner is a storefront-side kit, where the text said a foundation kit;
- a composing domain builds the claim a capacity effect carries, and the kit forwards it to the site without reading it — the design's "Claim construction stays domain-owned", which no permanent document held;
- in "An authenticated seller creates a capacity-backed listing", the storefront verifies the quantities and GPU model of the source's listing shape, where the text said "GPU quantity";
- in "Seller source provenance disagrees with the offer", the same.

**Never built.** Nothing this change proposed is left unbuilt, and no work moves from it to another change.

## Why

The storefront-side capacity client and the publication runtime are duplicated across
the VM and API-credits storefronts — `capacity_client` at 556 against 217 lines and
`publication_service` at 215 against 193 — and, before this change, absent from bare
metal, which could therefore neither reserve capacity nor publish listings.

Publication is close to identical between the two copies, which makes it the clearer
extraction. The capacity client is the more interesting one: the size gap suggests part
of VM's is genuine domain specificity rather than shared mechanism, and separating the
two is the substance of this change.

The seam these land on is established by `kit-storefront-composition-seam`, along with
the rule this change follows: an extracted concern leaves no domain-local implementation,
and a domain that lacked it gains it by composition.

## What Changes

- Move these concerns into the kit layer, with the domain supplying its contract, its
  configuration, and its domain-specific semantics.
- Compose all three domains onto the kit implementation and remove every domain-local
  copy in this change.
- Give bare metal these concerns by composition: its storefront reserves through `market_site_client` and publishes through `market_capacity_publication`.
  *2026-12-11:* this change composed VM and API credits. Bare metal's publication was put on the kit by `bare-metal-publication-reads-pool-declarations` on 2026-09-25, and bare metal reserves through the kit's capacity effects over its own aggregate capacity client ("Disposition").
- Record, per concern, where the existing implementations already diverged and which
  behavior was chosen — silently adopting one is how an extraction becomes a behavior
  change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `market-composition`: these concerns are kit-owned and composed by a domain rather than
  reimplemented per domain.

## Non-Goals

- Do not change observable behavior for any domain. Where the copies disagree, the
  divergence is resolved deliberately and recorded, not absorbed.
  *2026-12-11:* not kept, deliberately. `design.md`, "Implementation comparison and chosen behavior", records the behavior that changed: VM no longer invents a `default` site, availability is keyed by exact site and resource alone, and a missing, changed, or unconfigured binding fails closed.
- Do not extract concerns owned by the sibling extraction changes.
- Do not restructure domain package layouts.
- Do not build deployable stacks or e2e coverage — `bare-metal-and-credits-domain-stacks`
  delivers those.
- Do not change `core`, provisioning, registry, wire contracts, or persistence schemas.
  *2026-12-11:* not kept for requests and persistence. The work of 2026-08-15 under the promoted requirement added a required `capacity_source` to VM listing creation, a `capacity_site_id` to an API-credit listing's resource, and a bare-metal storefront table of selected site bindings. Marketplace 0.3.0 and 0.4.0 carry all three.

## Impact

- Affected code: new kit modules; the three domains' composition roots and their removed
  local copies.
- Affected tests: kit unit suites; each domain's suites for behavior preservation.
- Affected packaging: kit gains modules, domain wheels lose them; build targets,
  Dockerfile refresh entries, and lockfiles follow.
- Not affected: core, provisioning, registry, wire contracts, persistence, deployment
  topology.
  *2026-12-11:* requests and persistence were affected (the note under "Non-Goals").

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md` — re-confirm at implementation time; the
      kit-layer description is updated by `kit-storefront-composition-seam`.
      *2026-12-11:* checked from landed evidence: the hand promotion of 2026-08-15 (task 6.2) wrote the kit's ownership and the binding rule to it.
- [x] Existing subsystem specification — `openspec/specs/market-composition/spec.md`.
- [ ] New subsystem specification — none.

### Knowledge to promote

- These concerns are kit-owned and composed — `openspec/specs/market-composition/spec.md`.
  *2026-12-11:* there as "Kit-owned capacity and publication lifecycle". That a domain builds the claim is promoted with it by the corrective delta ("Disposition").

## Dependencies and Related Changes

- Depends on `kit-storefront-composition-seam` for the seam and the extraction rule.
- Sibling of the other extraction changes; independent of them.
- Consumed by `bare-metal-and-credits-domain-stacks`, which cannot deliver an end-to-end
  deal for a domain missing these concerns.
