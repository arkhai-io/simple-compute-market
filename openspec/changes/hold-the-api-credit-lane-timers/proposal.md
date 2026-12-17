# Hold the API-credit lane's timers

## Why

The API-credit lane completes a deal on every pipeline run, and its scenarios hold no
timer. The compute lanes' scenarios hold every timer their stages can meet and advance
each transition by a step, so that a stage observes only what it caused. The
API-credit lane's do not:

- **Neither module takes a hold.** The lane selects two modules
  (`e2e-tests/tests/e2e/roles/scenarios/apicredits/test_credits_deal_buyer_cli.py`,
  `test_credits_payment_deal.py`). The deal module steps the storefront's chain probe
  and its listing seed once, with every loop running; the payment module steps
  nothing. The credits storefront's six loops and both lane registries' loops run on
  their timers beside every stage.
- **What a stage finds can depend on which timer ran first.** The deal module moves
  lane time an hour forward, past the expiry of the two escrows it created, while
  settlement servicing collects on a 30-second timer: whether the seller collected
  either before the chain passed its expiry depends on how long the earlier stages
  took. The payment module's buyer settles, and settles again from its run log, while
  `payment-reconciliation`, which advances an accepted payment deal without the buyer,
  runs beside it. The payment module discovers the seeded listing because a timer, or
  the module before it, published it.
- **The rule that prevents this stops at the compute lanes.** `test-compatibility`'s
  "Scenarios hold shared services for the whole module" binds the modules a compute
  pipeline lane selects, and the source checks that enforce it read the VM and
  bare-metal lanes alone. The same capability's "A deployable domain's deal runs on
  every end-to-end run" already obliges every deployable domain's scenario to hold the
  storefront loops it depends on, and its companion records the API-credit lane as the
  one that does not.

Everything a hold needs exists. The credits storefront serves the kit's pause, resume
and step routes to the canonical client, the hold helpers the compute lanes use take
nothing of a lane, and the lane's profile already names both registries with their
administrator keys.

## What Changes

- **Every module the API-credit lane selects holds the lane's timers for the whole
  module**: the credits storefront's lifecycle loops and the lifecycle loops of both
  lane registries, through hold fixtures the lane's conftest builds on the shared
  helpers (design D1).
- **The source checks hold the lane to the rule.** A module the lane's marker
  expression selects without its holds, or one that releases a hold before its other
  cleanup, fails a check that names it (D2).
- **Each module steps what its stages depend on.** Both step the chain probe and the
  listing seed before discovery. Which transitions after discovery become stages, the
  seller's collection first among them, is the design's Q1.
- **The rule's permanent text covers every pipeline lane**: the requirement, the
  companion's current limits, the repository's deterministic-tests guidance and the
  lane's description.
- **The storefront's own tests are not part of it.** A test of the storefront's whole
  startup, the stopping of its loops at shutdown, and the question of which of its
  integration modules are rebuilt on the production application are
  `kit-owned-storefront-shell`'s (D3).

## Capabilities

### Modified Capabilities

- `test-compatibility`: "Scenarios hold shared services for the whole module" binds
  every pipeline lane and names the API-credit lane's holds; this change's delta
  modifies it as D1 and D2 settle it. "Pipeline scenarios advance only by their own
  steps" names the VM and bare-metal lanes; the design session's answer to Q1 settles
  how it reads for this lane, and no delta is written for it until then.

### New Capabilities

None.

## Non-Goals

- The API-credit storefront's startup test, its loop stop at shutdown, and any
  rebuilding of its integration modules (D3).
- Any change to storefront, registry or credits-service code. The hold uses routes and
  operations that exist.
- New end-to-end coverage of API-credit behaviour beyond what Q1 settles.
- The compute lanes' holds, and the lane's stack, doubles and lane time, which stay as
  they are.
- Evidence from a real host or a GPU (D5).

## Dependencies and Related Changes

- **No dependency** (D6).
- **`kit-owned-storefront-shell` took the storefront half of this change** (D3): the
  integration test of the API-credit storefront's whole startup, the stopping of its
  loops at shutdown, and the reading of "integration" for its existing modules. That
  change's proposal and this change's row in the change index name the move.
- `sign-multi-language-credits-middleware` adds gated-app scenarios for the TypeScript
  and Rust middleware. A module of them that the API-credit lane's marker expression
  selects comes under D1 through the source check, with no list to update.
- **Builds on**, all archived: `bare-metal-mock-provisioned-deal` (the lane),
  `kit-owned-storefront-loop-lifecycle` (the loop controller and its routes on every
  storefront), `shorten-the-end-to-end-pipeline` (the hold rule, its helpers and its
  source checks, for the compute lanes) and `drive-the-storefront-clock-in-lanes` (lane
  time).

## Impact

The lane's scenarios and conftest (`e2e-tests/tests/e2e/roles/scenarios/apicredits/`);
two source checks (`e2e-tests/tests/unit/test_scenario_lane_holds.py`,
`e2e-tests/tests/unit/test_scenario_cleanup_order.py`); `openspec/specs/test-compatibility/`;
`docs/guidance/repository/deterministic-tests.md`; `docs/development/TESTING.md`.

No release carries anything this change edits: the end-to-end harness is a development
image in `manifests/release-components.json`. No route, model, configuration key,
persisted record, image or chart changes, so nothing is owed to a deployment of any
release.

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md`
- [x] Existing subsystem specification: `test-compatibility` and its companion; with
  them `docs/guidance/repository/deterministic-tests.md` and
  `docs/development/TESTING.md`.
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/test-compatibility/spec.md`, "Scenarios hold shared services for
  the whole module"; `openspec/specs/test-compatibility/architecture.md`, "Current
  limits", which loses its sentence on this lane;
  `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then advance it
  explicitly"; `docs/development/TESTING.md`, "System Integration Tests (End-to-End)",
  the API-credit lane's description.
- D2: `openspec/specs/test-compatibility/spec.md`, the same requirement's source-check
  scenarios; `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then
  advance it explicitly".
- D3: no permanent destination — it says which change owns work, which the change
  index records while both are open.
- D4: no permanent destination — the change index's campaign records it.
- D5: no permanent destination — `docs/development/TESTING.md` already describes the
  lane's stack, which has no provisioning service.
- D6: no permanent destination — the change index's "Depends on" records it.
