# Design

Archived 2026-12-11 as delivered, in a documentation pass with no closeout review. "Context" through "Open Questions" below are the design as written on 2026-08-06 and revised through 2026-09-26, with "Implementation comparison and chosen behavior" added at implementation on 2026-08-15. Its requirement is `market-composition`'s "Kit-owned capacity and publication lifecycle", promoted by hand on 2026-08-15, rewritten since by `encapsulate-capacity-backing` and `activate-compute-leases-at-the-site`, and corrected in four places by this change's delta. Bare metal's share was built by `bare-metal-publication-reads-pool-declarations`. `proposal.md`, "Disposition", gives each. Notes dated 2026-12-11 say where a statement below does not hold.

## Context

Per-domain line counts and the absence of these concerns in bare metal are recorded in
`kit-storefront-composition-seam`'s `design.md`, measured 2026-08-06. Re-verify before
implementing.

*2026-12-11:* that design records each storefront's whole size and that bare metal lacked these concerns. The counts per concern are in this change's `proposal.md`, "Why", and re-measured under "Implementation comparison and chosen behavior".

## Goals / Non-Goals

**Goals:** one implementation of these concerns, composed by every domain; bare metal
gains them.

**Non-Goals:** behavior change, sibling concerns, layout churn, core changes.

## Decisions

### Publication and the capacity client are grouped because listings depend on capacity

A publication runtime derives listings from available capacity, so extracting one without
the other leaves the seam cutting between a derivation and its input. They are smaller
together than the settlement group and share a single data flow.

### The capacity client's size gap is the thing to analyse, not to assume

556 lines against 217 is too large to be explained by codecs and configuration alone.
Plausible sources: multi-site aggregation and placement, the projection cache, and
site-pinned claim routing — all of which are arguably generic and arguably VM-specific
depending on whether a second domain ever aggregates sites.

The change must decide per capability rather than moving the whole file or none of it.
The default should be to extract only what a second consumer demonstrably needs, since
generalizing a capability with one consumer produces an abstraction shaped entirely by
that consumer.

`site_projection_cache` and `multi_registry_client` exist only in the VM storefront and
are deliberately out of scope for the same reason: no second consumer exists to shape
them.

*2026-12-11:* neither is in the VM storefront. `multi_registry_client` is `core_storefront.multi_registry_client`, and was in `core` before this change was implemented. `site_projection_cache` was replaced by the kit's `SiteProjectionState`, which the VM and bare-metal storefronts each hold once per process, by `share-site-projection-state` (archived 2026-10-19).

### Claim construction stays domain-owned

What a claim contains is domain semantics — a compute claim carries dimensions, a credits
claim carries units. The client's reserve, commit, and release handling is not. This is
the cleanest division in the change and should be stated so the extraction does not drag
claim shape into kit.

### Implementation comparison and chosen behavior

The re-verification at implementation time found 675 lines in the VM
`capacity_client.py` after prerequisite work, 263 in API credits, and no
equivalent bare-metal runtime. VM publication was 267 lines and API-credit
publication 213; bare metal had pure candidate/projection helpers but no
registry lifecycle.

The copies diverged in four load-bearing ways:

- API credits configured a distinct trusted authority set per stable site ID;
  VM applied one configured authority set to every URL and also invented a
  `default` site from `authority_url` or the provisioning URL. The kit models
  explicit `CapacitySite` entries and permits either trust-set shape through
  injection, but never invents a site or URL.
- VM handled mixed-direction `capacity_changed` deltas by closing and reopening;
  API credits handled only consuming and released deltas. Delta delivery and
  close-before-reopen order moved to kit while the candidate hook chooses the
  affected domain candidates; VM retains the mixed-direction rule.
- VM duplicated home-site availability under a `(None, resource_id)` key and
  both domains could search another site for the same resource. The selected
  authority is market state, so the shared projection exposes only exact
  `(site_id, resource_id)` keys and recorded bindings never fan out on retry.
- Publication callbacks differed in schema validation, event fields, and stale
  candidate selection. Those are genuine domain semantics and remain injected
  hooks. Registry fan-out, result persistence, target selection, local status
  transitions, and deterministic close-before-reopen execution moved to kit.

Each publication candidate now carries
`CapacityBinding(site_id, offering_mode, source_id)`. The domain codec proves
that the selected Resource Pool declares that offering mode and projects the
same mode publicly. Kit compares the supplied binding with durable state before
publish, close, reopen, reserve, commit, or release. Missing, changed, or
unconfigured bindings fail closed rather than entering placement or recovery
fallback.

*2026-12-11:* the binding is `PublicationBinding(site_id, offering_mode, source_id, backing)`, carried by every candidate and built only through the kit's `publication_binding`, since `encapsulate-capacity-backing` (archived 2026-10-14). The effects compared against it are those above and lease activation and lease truncation, each through the kit's `CapacityEffects`.

*2026-12-11:* the choices above changed what a storefront does in three ways: no invented `default` site, no availability under a key without a site, and no placement or recovery fallback for a missing binding. "Goals / Non-Goals" and "Migration Plan" say otherwise (`proposal.md`, "Non-Goals", notes).

## Risks / Trade-offs

- **[Over-extracting the capacity client]** → Named above. Extract what a second
  consumer needs; leave single-consumer capabilities in the domain.
- **[Under-extracting and leaving bare metal unable to reserve]** → The opposite failure.
  The completion test is whether bare metal can reserve and publish by composition.
- **[Claim shape drifts into kit]** → Would reintroduce the compute-vocabulary problem
  that `kit/site` already demonstrates.
- **[Collides with in-flight capacity work]** → Goals 2, 3, and 5 all modify capacity
  client behavior. Extraction after those land is likely cheaper than during.
  *2026-12-11:* the extraction landed first ("Open Questions").

## Migration Plan

Extract, compose all three domains, remove every copy, then packaging follow-through.
Rollback is a code revert; no persisted state or wire surface changes.

*2026-12-11:* requests and persisted state changed with it: a required `capacity_source` on VM listing creation, a `capacity_site_id` on an API-credit listing's resource, and a bare-metal storefront table of selected site bindings (`proposal.md`, "Non-Goals", note). Marketplace 0.3.0 and 0.4.0 carry them.

## Open Questions

None. The extraction landed ahead of the negotiation and capacity changes that modify
the same code, which are written against the kit hooks rather than a domain copy.
