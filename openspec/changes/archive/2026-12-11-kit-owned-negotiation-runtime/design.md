# Design

Archived 2026-12-11 as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review, and with `--skip-specs`; `proposal.md`'s "Disposition" says what was delivered, why the delta is not merged, and which change owns what is left in the code. Below is the design as recorded when the change was implemented on 2026-08-15 and amended on 2026-09-26 and 2026-10-01: "Risks / Trade-offs" is the plan's, written before implementation. Notes dated 2026-12-11 say where a statement no longer holds.

The requirement "Kit-owned synchronous negotiation runtime" was written into `openspec/specs/market-composition/spec.md` by hand on 2026-08-15 and modified by `bare-metal-mock-provisioned-deal` (archived 2026-10-09), which also composed bare metal onto the runtime. Three small leftovers of the extraction are `kit-owned-storefront-shell`'s: the kit classifying a missing floor price by a domain's error message, the `stage_event` imports inside functions of the VM and API-credit adapters, and surviving names of the deleted `sync_negotiation` module with a wheel test that omits bare metal.

## Context

At implementation time the domain-local files were 1,324 lines for VM and 652
lines for API credits. Bare metal still had no synchronous negotiation runtime.
The larger VM count included later hosted-settlement, resource-shape, and
capacity-hold work that had landed after the proposal's original measurement.

*2026-12-11:* bare metal had a negotiation service of its own at the time, round zero
only, as "Bare-metal consumption" below says. It had no runtime with later rounds.

## Goals / Non-Goals

**Goals:** one implementation of these concerns, composed by every domain; bare metal
gains them.

*2026-12-11:* this change composed VM and API credits. Bare metal gained the runtime
through `bare-metal-mock-provisioned-deal`.

**Non-Goals:** behavior change, sibling concerns, layout churn, core changes.

## Decisions

### The protocol is the mechanism; everything domain-shaped is already a hook

The negotiation runtime already calls out to the domain contract for codecs and for the
seller policy hook. Those call sites are the seam, and they are why this concern is
extractable at all despite its size — the domain-specific parts are already named and
injected rather than interleaved.

What is not yet separated is configuration: timeouts, watchdog intervals, and escrow
proposal handling read from a domain's own settings module. Those become supplied values.

*2026-12-11:* the kit takes no configuration. It has no timeout and no watchdog interval:
each domain's adapter reads its own settings inside the hooks it supplies, and the
stale-negotiation watchdog is `kit/storefront`'s.

### Drift disposition

The two copies shared round creation, transcript append/load, seller-policy
evaluation, terminal success/failure, and acceptance persistence, but differed
at every domain-shaped edge:

- VM alone rejected a round-zero compute resource shape that disagreed with the
  listing and derived duration/start terms for accepted VM service.
- API credits alone validated quota and existing-key ownership, multiplied its
  price bound by quantity, persisted quantity/key intent, and treated service
  terms as durationless.
- Each domain built different accepted artifacts and used a different
  best-effort post-acceptance hold.
- VM had accumulated the stricter principal, listing-state, and acceptance
  guards; API credits had the same protocol states but fewer pre-effect checks.

The resolution makes canonical buyer/seller and authenticated-actor checks,
recorded-listing resolution, terminal-state rejection, transcript ordering, and
the single acceptance chokepoint universal. It keeps resource-shape validation,
quota/key validation, price reference, configuration, agreement terms,
artifact construction, accepted-input persistence, and hold placement in
injected domain hooks. Continuation additionally asks the selected domain to
compare its persisted accepted inputs with the transcript before policy or
acceptance effects. This adopts the VM protocol guards for every domain without
adopting VM payload semantics.

### Bare-metal consumption

The kit API exposes opening and continuation resolvers plus one complete opaque
domain hook set, so a domain supplies its own codecs and policy without importing
VM or API-credit code. VM and API credits are the concrete migrations in this
change. The bare-metal storefront carries a domain-local negotiation service and
its own negotiate routes beside the kit; composing it onto these hooks is
`bare-metal-mock-provisioned-deal`'s, which is why this change's
acceptance boundary is the VM and API-credit compositions.

*2026-12-11:* done. `bare-metal-mock-provisioned-deal` deleted bare metal's negotiation
service and composed its storefront onto these hooks
(`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/negotiation_runtime.py`).
Bare metal's own negotiate routes remain, calling the kit runtime, until
`unify-vm-and-bare-metal-storefronts` removes them.

## Risks / Trade-offs

- **[A VM guard is imposed on a domain it does not fit]** → The main risk. Each guard
  gets an explicit disposition rather than travelling with the mechanism.
- **[The two copies' terminal-state vocabularies differ]** → Likely; they persist to
  different schemas. The vocabulary is domain-supplied, the sweep is not.
- **[914 lines is too large to move in one section]** → Break by protocol phase — round
  zero, continuation, accept — rather than by file, and land each with all three domains
  composed.
- **[Extraction collides with in-flight negotiation changes]** → Goal 2 and Goal 5 both
  modify this runtime. Sequencing matters more here than for the sibling extractions;
  coordinate rather than rebasing repeatedly.

*2026-12-11:* as built, two domains were composed, in one commit. The terminal vocabulary
is the kit's, `success` and `failure`, not a domain's. The guard dispositions are "Drift
disposition" above.

## Migration Plan

Extract the mechanism, compose every existing VM and API-credit caller, remove
both copies, expose the complete seam for bare metal's composition, then
complete packaging. Rollback is a code revert; no persisted state or wire
surface changes.

## Resolved sequencing

The extraction landed behind injected adapters after the in-flight VM and
API-credit behavior was present. Domain-local lifecycle modules were deleted,
so subsequent negotiation changes must modify the kit protocol or the owning
domain hook rather than patching one of two copies.
