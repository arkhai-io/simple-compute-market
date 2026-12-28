*Archived 2026-12-11 as delivered in part, with `--skip-specs`, in a documentation pass
outside the workflow's closeout steps and with no closeout review. The change predates
the workflow: it has no workflow branch, review, or validation record, and this pass ran
no suite. What follows the note is the proposal as it stood, with dated corrections where
a statement would mislead; `tasks.md` gives each task's disposition.*

*What this change built, on 2026-08-15, and where it is now.* The domain-neutral deal
state and helpers (`e2e-tests/tests/e2e/roles/helpers/domain_deal.py`); the API-credit
complete-deal scenario on them
(`e2e-tests/tests/e2e/roles/scenarios/apicredits/test_credits_deal_buyer_cli.py`), which
the API-credit lane runs on every pipeline run; the bare-metal stack
(`domains/bare_metal/compose.yml`, `compose.bare-metal.yml`) and the seller quickstart's
sections on standing it up (`docs/bare-metal-seller-quickstart.md`); the real-host
bare-metal deal scenario
(`e2e-tests/tests/e2e/roles/scenarios/bare_metal/test_bare_metal_deal.py`, marker
`e2e_bare_metal_deal`, in no lane); and two requirements written into the permanent
specifications by hand, `deployment-state`'s "Deployable stack per market domain" and
`test-compatibility`'s "Per-domain end-to-end deal path". The release tags
`marketplace-v0.3.0` and `marketplace-v0.4.0` both carry these files.

*What other changes delivered.* `bare-metal-mock-provisioned-deal` (archived 2026-10-09)
composed bare metal onto the kit negotiation runtime and gave it the complete deal its
lane runs on every pipeline run. `kit-storefront-composition-seam`,
`kit-owned-negotiation-runtime` and `kit-owned-capacity-and-publication` each removed
the API-credit copy of the concern they extracted, under `market-composition`'s "An
extracted concern leaves no domain-local implementation", so no recomposition was left
for this change: the API-credit storefront holds no implementation of a concern extracted
so far. `share-site-projection-state`
(archived 2026-10-19) added the two-release topology, its render tests and its values
files. `spot-deals-through-arkhai-payments` (archived 2026-11-16) and
`repair-compute-purchase-recovery` (archived 2026-10-30) replaced the buyer's `teardown`
with the shared `end` verb and reconciled the real-host scenario's command forms.

*What is moot.* `unify-vm-and-bare-metal-storefronts` makes one compute storefront serve
VM and bare metal and removes bare metal's own storefront program, image, chart and
stack. Goal 4's completion test accordingly names API credits and the compute storefront.
The stack work written for a separate bare-metal storefront (tasks 3.2, 3.4 and 3.5, and
the quickstart of 3.3) is delivered and is rewritten or removed by that change, which
also owns bare metal's own routes, runtime and server (tasks 4a.3 to 4a.6, moved
2026-11-27).

*What was never built, and where it goes.* The section 4b tasks were drafted as
verifications of the bare-metal buyer command, but four describe behaviour it does not
have:

- Refusing private-key material and requiring an OpenSSH public-key line, and validating
  the demand before the run starts (the unbuilt half of 4b.6): owed, by
  `buyers-use-the-storefront-client`, as one buyer-side rule for both compute buyers with
  no change to the provision envelope.
- Strict decoding of the buyer's `result` and `access` reads (4b.8): owed, by
  `buyers-use-the-storefront-client`.
- One run shape for `buy` and `request-introduction` (4b.10): owed, by
  `buyers-use-the-storefront-client`.
- Resuming an interrupted bare-metal negotiation (4b.2): dropped, as never built. No
  `market bare-metal` command resumes a negotiation; `buy --from` re-enters a committed
  deal's watchdog only.

Whether the standalone real-host scenario `e2e_bare_metal_deal` stays beside the
real-provisioning qualification scenario, which drives the same installed commands on a
real host, is `complete-real-provisioning-qualification`'s to decide. The API-credit
storefront's listing service still reads its domain contract from a module getter on each
request (`tasks.md`, section 4a's note); that piece is `kit-owned-storefront-shell`'s,
whose proposal states it.

*The delta specifications are not merged.* Two of the eight requirements were promoted by
hand in August 2026 under titles that exist, in fuller text than the deltas hold:
"Deployable stack per market domain" and "Per-domain end-to-end deal path". The six
bare-metal buyer requirements were drafts carried over from `bare-metal-buyer-domain` and
`bare-metal-mock-provisioned-deal`, never settled in a design session, and are not
promoted: "Bare-metal buyer ships as a clean wheel contribution" and "Bare-metal buyer
dependencies point downward" restate rules the permanent documents hold for every domain;
"Buyer teardown is authenticated and idempotent" is superseded by `buyer-orchestration`'s
"Compute buyers end delivery through the canonical lifecycle client"; and "Bare-metal
negotiation preserves demand and authority ownership", "Bare-metal demand is exact and
buyer-bounded" and "Bare-metal result and evidence decode strictly" state behaviour that
is partly unbuilt. The change that builds the owed behaviour writes its requirements.

## Why

Goal 4's capability is two viable domains: bare metal and API credits, deployable and
testable end to end. The kit extractions make them buildable by composition; this change
is what proves they work.

Bare metal has a compose stack, its own end-to-end lane, an installable buyer
contribution, a seller composition that starts through the shared shell and composes
kit publication, and a real-host deal scenario. What it lacks is the part of "viable"
that is about composition rather than presence: it still carries a domain-local copy
of the negotiation lifecycle (`negotiation_service.py`, `negotiation.py`, and the
`/api/v1/negotiate/*` and listing routes in `api.py`) beside the kit that owns it for
every other domain. API credits completes deals with its own implementations of
concerns the kit owns. A domain that passes an end-to-end scenario over a parallel
implementation satisfies the letter of the completion test and none of its value.

*2026-12-11:* neither statement holds today. Bare metal negotiates through the kit
negotiation runtime
(`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/negotiation_runtime.py`);
`negotiation_service.py` is gone and `negotiation.py` holds the seller's policy chain. Its
own negotiate and listing routes in `api.py` remain, and are
`unify-vm-and-bare-metal-storefronts`'s to delete. The API-credit storefront composes the
kit's negotiation, settlement, capacity and publication runtimes.

## What Changes

- Verify the bare-metal buyer command's demand, route refusal, strict decoding, and
  teardown requirements.
- Complete the bare-metal deployable stack: the seller quickstart, render coverage
  for VM-only, bare-metal-only, and combined seller profiles, and operator examples
  exposing separately composed roles.
- Verify the bare-metal buyer's negotiation ownership and transcript-exact resume,
  clean wheel, independent authorities, and package boundary, and promote them.
- Add end-to-end scenarios covering a complete deal for each of the two domains:
  discovery, negotiation, settlement, delivery, and teardown. The bare-metal deal
  that runs on every pipeline run is `bare-metal-mock-provisioned-deal`'s; the
  real-host run is the protected lane's.
- Recompose the API-credits storefront so it retains no local implementation of a concern
  the kit extractions own — the domain becomes configuration and codecs over kit, which
  is what "viable" means under this goal rather than merely "works."
- Confirm the completion test for the goal: each domain runs a full deal through a
  composed storefront with no domain-local copy of an extracted concern.

*2026-12-11:* what became of each item is in the note at the top and, task by task, in
`tasks.md`. Two corrections to the list itself: the buyer's verb is `end`, with
`teardown` its deprecated alias; and a release that runs both compute storefronts on one
provisioning service is refused, not rendered
(`helm/tests/test_release_topology.py`,
`test_one_release_running_both_storefronts_on_its_provisioning_service_is_refused`), so
there is no combined seller profile to cover.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `deployment-state`: bare metal has a deployable stack alongside the existing domains';
  the bare-metal buyer ships as a clean wheel and addresses independently configured
  authorities.
- `test-compatibility`: an end-to-end deal path is proven per market domain rather than
  for one domain only; the bare-metal buyer wheel's dependencies point downward and
  a package-boundary suite enforces it.
- `negotiation-protocol`: a bare-metal opening carries only buyer-owned demand and
  resumes transcript-exact.
- `buyer-orchestration`: the bare-metal demand is exact and buyer-bounded, public result
  and evidence decode strictly, and buyer teardown is authenticated and idempotent.

## Non-Goals

- Do not extract further concerns. If a domain still needs one, that is a finding for the
  owning extraction change, not work to absorb here. Composing bare metal onto a kit
  that exists is not extraction.
- Do not build the bare-metal buyer; it exists. This change verifies it.
- Do not build the bare-metal mock, the lifecycle pause/step controls, or bare metal's
  composition onto the kit negotiation runtime (4a.1, 4a.2, and the runtime half of
  4a.3); `bare-metal-mock-provisioned-deal` owns them and supplies the pipeline deal
  evidence.
- Do not move bare metal's negotiate and listing routes or reduce its runtime and
  server (4a.3 to 4a.6); `unify-vm-and-bare-metal-storefronts` owns them and deletes
  them when one compute storefront serves bare metal.
- Do not add a Kubernetes-pod, inference-token, or model-training domain. This change
  delivers the two named domains; the vision they demonstrate is what makes the next ones
  cheap.
- Do not restructure domain package layouts.
- Do not change VM behavior, deployment, or e2e coverage beyond what shared fixtures
  require.

## Impact

- Affected code: the bare-metal buyer CLI; the API-credits storefront's remaining local
  implementations; the bare-metal quickstart.
- Affected tests: the e2e suite gains per-domain deal paths; shared fixtures and helpers
  may need generalizing away from VM assumptions.
- Affected deployment: a new stack definition; Helm coverage follows the existing
  per-domain pattern.
- Not affected: core, kit, provisioning, registry, wire contracts, persistence.

*2026-12-11:* this change changed neither the buyer CLI nor the API-credit storefront.
The stack definition exists. API credits has no Helm chart and runs only under Compose
(`docs/development/DEPLOYMENT_AND_CONFIG.md`, "Current limits"); this change added none
and no change owes one.

## Permanent documentation impact

- [x] `docs/development/TESTING.md` — what an end-to-end deal path proves and that it is
      proven per domain.
- [x] Existing subsystem specification — `openspec/specs/deployment-state/spec.md`,
      `openspec/specs/test-compatibility/spec.md`,
      `openspec/specs/negotiation-protocol/spec.md`, and
      `openspec/specs/buyer-orchestration/spec.md`.
- [ ] New subsystem specification — none.
- [x] `docs/bare-metal-seller-quickstart.md` — standing up the stack.

*2026-12-11:* what an end-to-end deal path proves is in
`docs/guidance/repository/deal-scenarios.md`, "A complete deal per domain", which
`TESTING.md` links. Of the four specifications, `deployment-state` and
`test-compatibility` each hold the one requirement the note at the top names;
`negotiation-protocol` and `buyer-orchestration` received nothing from this change.

### Knowledge to promote

- An end-to-end deal path is proven per market domain, not for one domain only —
  `openspec/specs/test-compatibility/spec.md`.
- Every market domain intended for deployment has a deployable stack —
  `openspec/specs/deployment-state/spec.md`.
- The bare-metal buyer is a clean wheel that addresses independent authorities —
  `openspec/specs/deployment-state/spec.md`.
- A bare-metal opening carries only buyer-owned demand; resume is transcript-exact —
  `openspec/specs/negotiation-protocol/spec.md`.
- The bare-metal demand is exact and buyer-bounded; public result and evidence decode
  strictly; buyer teardown is authenticated and idempotent —
  `openspec/specs/buyer-orchestration/spec.md`.
- Why bare metal's composition onto the kit is not an extraction, and how the
  bare-metal requirements are split between this change and the mock-provisioned
  deal — this change's `design.md`.

## Dependencies and Related Changes

- Depends on the kit extraction changes; the seam and the negotiation and
  capacity/publication kits are in place for VM and API credits. A domain missing an
  extracted concern cannot pass this change's completion test.
- `bare-metal-mock-provisioned-deal` supplies the bare-metal deal evidence that runs
  on every pipeline run, composes bare metal onto the kit negotiation runtime, and owns
  the storefront half of idempotent teardown and restart recovery. The buyer CLI
  requirements (exact demand, route refusal, strict decoding, CLI teardown) moved from
  it to this change's 4b.6–4b.9 on 2026-10-01.
- `unify-vm-and-bare-metal-storefronts` took tasks 4a.3 to 4a.6 on 2026-11-27. It makes
  one compute storefront serve VM and bare metal and deletes bare metal's own routes,
  runtime and server, so they are not moved onto shared routes here. It does not
  depend on this change.
- The deployment shape is settled there: bare metal runs as a registration of the one
  compute storefront. This change's stack and scenarios do not depend on the shape.
  *2026-12-11:* its tasks 3.2, 3.4 and 3.5 concerned nothing but the shape, and are moot.
- `bare-metal-buyer-domain` and `market-platform-bare-metal-10-storefront-composition`
  (archived) planned the buyer package and the seller composition this change
  verifies; their disposition records are in their archived headers.
