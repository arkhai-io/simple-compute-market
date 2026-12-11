## Disposition (2026-12-11)

Archived as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review, and with `--skip-specs`. Below this section is the proposal as written before the change was implemented on 2026-08-15 and amended on 2026-09-26, with a note dated 2026-12-11 wherever a statement would mislead a reader of the archive.

**Delivered, and carried by marketplace 0.3.0 and 0.4.0.** `kit/negotiation-runtime` (`market_negotiation_runtime`, the distribution `arkhai-kit-negotiation-runtime`) owns the signed synchronous negotiation lifecycle: round order, canonical-principal checks, the durable transcript, terminal states, continuation recovery, and the acceptance chokepoint. The VM and API-credit storefronts each build one `NegotiationRuntime` from their own opening and continuation resolvers and one `NegotiationDomainHooks` set (each storefront's `negotiation_runtime.py`), and keep no lifecycle copy: the two `utils/sync_negotiation.py` modules and core storefront's interim `negotiation_sync.py` no longer exist.

**Bare metal was composed by another change.** This change left bare metal on a negotiation service of its own. `bare-metal-mock-provisioned-deal` (archived 2026-10-09) composed it onto the kit runtime and deleted that service, so all three storefronts negotiate through the one runtime. Bare metal still serves its own negotiate routes over it, which `unify-vm-and-bare-metal-storefronts` removes.

**The delta is not merged.** The requirement "Kit-owned synchronous negotiation runtime" was written into `openspec/specs/market-composition/spec.md` by hand on 2026-08-15, in other words than the delta's, and `bare-metal-mock-provisioned-deal` later modified it to its present text. The delta is an ADDED requirement of the same title, which the archive refuses to merge, and the permanent text states everything it does: its rule that a domain lacking the runtime gains it by composition is also `market-composition`'s "An extracted concern leaves no domain-local implementation".

**Not run for this change.** It has no branch, review, workflow log, or validation record. Its validation tasks and the end-to-end pipeline and packaging parts of its closeout were not run for it; `tasks.md` says beside each what landed evidence shows instead.

**Left in the code, owned by `kit-owned-storefront-shell`.** Three small leftovers of the extraction:

- The kit classifies one domain refusal by its message. `NegotiationRuntime`'s opening (`kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`, `_plan_opening`) answers `no_floor_price` when a `ValueError` from the domain's round evaluation contains `price-less` or `default_min_price`, the name of a seller configuration key the VM and API-credit pricing modules put in their messages. The classification belongs in each domain's `evaluate_round` hook.
- The VM and API-credit adapters import `stage_event` inside functions (`_place_capacity_hold` and `build_vm_negotiation_runtime`; `build_api_credit_negotiation_runtime`), with no recorded reason; the bare-metal adapter imports it at module level.
- Names of the deleted module survive: a docstring in `domains/vms/negotiation/src/arkhai_vms_negotiation/rl/torch_arkhai_strategy.py` cites `sync_negotiation`, storefront test files are still named `test_sync_negotiation*`, and `test_migrated_storefront_wheels_require_negotiation_runtime` (`domains/apicredits/tests/test_distribution.py`) checks the VM and API-credit storefront wheels and not bare metal's, which requires the kit too.

## Why

The synchronous negotiation runtime is the largest duplicated concern in the storefront
role: 914 lines in the VM storefront and 609 in the API-credits storefront, two
hand-maintained implementations of one protocol. Bare metal has no implementation at
all, which is a large part of why it cannot complete a deal.

*2026-12-11:* bare metal had a negotiation service of its own when this was implemented, one that opens a negotiation and has no later rounds or force-accept. This change did not touch it; see "Disposition".

What differs between the two copies is which codecs normalize a round, which policy hook
runs, and which configuration supplies timeouts. What is identical is the protocol
itself: round persistence, terminal-state handling, the accept chokepoints, and the
guards around them. That is the division the kit seam exists for.

The cost of leaving it duplicated is visible in this repository already. Round-zero
guards, hold placement, and shape rejection have each been added to the VM
implementation and not the other, so a capability that reads as "the market does X"
is really "the VM market does X."

The seam these land on is established by `kit-storefront-composition-seam`, along with
the rule this change follows: an extracted concern leaves no domain-local
implementation, and a domain that lacked it gains it by composition.

## What Changes

- Move the synchronous negotiation runtime (`sync_negotiation`) into the kit layer, with the domain supplying its contract, its
  configuration, and its domain-specific semantics.
- Compose the VM and API-credit storefronts onto the kit implementation and remove
  every domain-local copy in this change.
- Expose the complete opening/continuation resolvers and domain hook set so the
  bare-metal storefront can compose the same runtime with its own codecs and policy.
  Bare metal's composition — replacing its domain-local negotiation service and
  routes — is `bare-metal-and-credits-domain-stacks`', whose acceptance boundary is
  no domain-local copy of an extracted concern.
  *2026-12-11:* the composition was delivered by `bare-metal-mock-provisioned-deal`
  (archived 2026-10-09), to which it moved on 2026-10-01. Bare metal's own routes moved
  to `unify-vm-and-bare-metal-storefronts` on 2026-11-27.
- Record, per concern, where the existing implementations already diverged and which
  behavior was chosen — silently adopting one is how an extraction becomes a behavior
  change.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `market-composition`: The synchronous negotiation runtime is kit-owned and composed by a domain rather than
  reimplemented per domain.

## Non-Goals

- Do not change observable behavior for any domain. Where the copies disagree, the
  divergence is resolved deliberately and recorded, not absorbed.
- Do not extract concerns owned by the sibling extraction changes.
- Do not restructure domain package layouts.
- Do not build deployable stacks or e2e coverage —
  `bare-metal-and-credits-domain-stacks` delivers those.
- Do not change `core`, provisioning, registry, wire contracts, or persistence schemas.

*2026-12-11:* the core package (`market_core`) is unchanged. Core storefront is not: the
change deleted its interim lifecycle module, `negotiation_sync.py`, and edited its
negotiation service. The bare-metal deal that runs in the pipeline came from
`bare-metal-mock-provisioned-deal`.

## Impact

- Affected code: new kit modules; the three domains' composition roots and their removed
  local copies.
- Affected tests: kit unit suites for the extracted concerns; each domain's suites for
  behavior preservation.
- Affected packaging: kit gains modules, domain wheels lose them; build targets,
  Dockerfile refresh entries, and lockfiles follow.
- Not affected: core, provisioning, registry, wire contracts, persistence, deployment
  topology.

*2026-12-11:* two domains' composition roots, VM's and API credits', and core storefront's
interim module, not three domains'. The packaging surfaces named here have since changed:
no workflow or Dockerfile names the wheel, and the kit is listed in
`manifests/release-components.json` and `docs/guidance/repository/published-packages.md`.

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md` — re-confirm at implementation time; the
      kit-layer description is updated by `kit-storefront-composition-seam`.
- [x] Existing subsystem specification — `openspec/specs/market-composition/spec.md`.
- [ ] New subsystem specification — none.

*2026-12-11:* the change did write `docs/development/ARCHITECTURE.md`, and
`docs/development/TESTING.md` and the roadmap's Goal 4 with it. That text has since
moved: the runtime's composition is described in
`openspec/specs/market-composition/architecture.md`, "Negotiation runtime composition",
the kit layer and the negotiation flow in `docs/development/ARCHITECTURE.md`, and the
rule that the protocol is tested once in the kit in
`openspec/specs/negotiation-protocol/testing.md`.

### Knowledge to promote

- The synchronous negotiation runtime is kit-owned and composed —
  `openspec/specs/market-composition/spec.md`.

## Dependencies and Related Changes

- Depends on `kit-storefront-composition-seam` for the seam and the extraction rule.
- Sibling of the other extraction changes; independent of them and landable in any
  order among themselves.
- Consumed by `bare-metal-and-credits-domain-stacks`, which cannot deliver an
  end-to-end deal for a domain missing these concerns.

*2026-12-11:* consumed first by `bare-metal-mock-provisioned-deal`, which delivered the
bare-metal deal, and by every later change to negotiation, each of which changed the kit
or one domain's hooks.
