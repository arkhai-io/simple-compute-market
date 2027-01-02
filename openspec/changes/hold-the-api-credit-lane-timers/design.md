# Design: hold-the-api-credit-lane-timers

## Context

**The lane.** API credits has an end-to-end lane of its own, a job of every pipeline
run (`.github/workflows/e2e.yml`, `e2e-apicredits`; `e2e-tests/Makefile`,
`test-e2e-apicredits`). Its Compose stack runs the credits registry, the credits
service, the credits storefront, the gated sample app, a compute-schema registry of the
lane's own, the payments and mediation doubles and the dev chain
(`compose.apicredits.yml`, `compose.apicredits-local.yml`,
`compose.payments-double.yml`, `compose.apicredits-lane.yml`). It runs no provisioning
service. Every party runs on one injected lane time the scenario sets
(`e2e-tests/config/config-apicredits-lane.yml`, `lane_time`).

The lane selects its modules by marker (`e2e-tests/Makefile`, `E2E_APICREDITS_MODULE`),
and both are under `e2e-tests/tests/e2e/roles/scenarios/apicredits/`:

- `test_credits_deal_buyer_cli.py` buys three credits into a new key with
  `market credits buy` over an Alkahest escrow, consumes them until the sample app
  answers 402, buys three more into the same key, consumes one, moves lane time an hour
  forward and consumes the last two.
- `test_credits_payment_deal.py` buys through the payments double, settles a second
  time from the buyer's run log, and has the seller refund the payment.

**The timers the lane runs.** The credits storefront registers its loops on the one kit
loop controller
(`domains/apicredits/storefront/src/apicredits_storefront/lifecycle_steps.py`,
`register_api_credit_loops`), and the lane's configuration composes all six
(`domains/apicredits/storefront/storefront.credits.lane.toml`):

| Loop | Interval in the lane | One cycle |
|---|---|---|
| `alkahest-chain-probe` | 30 s, first cycle at start | probes each configured chain; settlement readiness reads its last result |
| `listing-seed` | 2 s until it is done | one attempt at the configured seed listing |
| `settlement-servicing` | 30 s | services each due settlement obligation: checks its conditions and collects it |
| `payment-reconciliation` | 30 s | advances accepted payment deals a buyer has not settled, without the buyer |
| `negotiation-watchdog` | 60 s | abandons negotiation threads idle for 1800 s |
| `capacity-events` | 1 s | drains each site's quota capacity events; a fan-out with one child per site |

`capacity-events` is the one loop with a dry run. Settlement servicing is the only
caller of the settlement runtime's collection
(`kit/settlement-runtime/src/market_settlement_runtime/servicing.py`): a buyer's
settle request verifies the escrow, issues the credits and delivers the key inside
the request
(`domains/apicredits/storefront/src/apicredits_storefront/settlement_stages.py`), and
the seller's collection of the escrow is left to the sweep.

Each of the lane's two registries runs its custody loops whatever its RFQ setting: the
RFQ deadline worker, the introduction retention sweep, and re-encryption while it
offers RFQs (`core/registry/src/core_registry/main.py`). They act on the registry's
clock, which lane time moves. The credits service and the sample app run no lifecycle
loop. The credits service's one timer is its admission core's sweep of expired replay
rows, which every authority in every lane runs and no lane holds.

**What the modules do about them.** Neither module takes a hold, and the lane's
`conftest.py` defines no hold fixture. The deal module steps `alkahest-chain-probe`
and then `listing-seed` once, through the storefront's generated client, before
discovery; the loops are running while it does. The payment module steps nothing: it
discovers the seeded listing because the seed's timer, or the deal module before it,
has already published it. Every other loop runs on its timer beside the stages. The
deal module's two escrows expire 3600 s after they are created (`--expiration 3600`),
and its last stage moves lane time 3600 s forward, the dev chain's included, with
settlement servicing unheld: whether the seller has collected an escrow before the
chain passes its expiry depends on how many 30-second sweeps the earlier stages left
time for. The payment module's buyer settles, and settles again from the run log,
while `payment-reconciliation` is free to advance the same deal without it.

**What a hold is built from.** The credits storefront's specification declares the
administrator's lifecycle operations, which the kit's handlers serve: pause, resume, a
cycle of one loop, and a dry run
(`domains/apicredits/storefront/src/apicredits_storefront/openapi.json`; `routes.py`).
The lane reaches them through that storefront's generated client, whose methods are the
canonical client's by other names (`admin_run_lifecycle_cycle_sync`, for one). The hold
and step helpers every compute lane uses take the canonical storefront client's
administrator, or a registry administrator, and nothing of a lane: `storefront_loops_held`, `assert_storefront_loops_held`,
`registry_loops_held`, `advance_storefront` and `dry_run_storefront`
(`e2e-tests/tests/e2e/roles/helpers/compute_deal.py`). The VM and bare-metal lanes'
conftests build module-scoped fixtures named `storefront_loops_held` and
`registry_loops_held` on them
(`e2e-tests/tests/e2e/roles/scenarios/bare_metal/conftest.py`), the registry fixture
over every registry the run's `lane_time` section names with an administrator key
(`e2e-tests/tests/e2e/roles/helpers/lane_time.py`, `registry_admins_from`). The
API-credit lane's section names both of its registries with one, and its conftest
already builds the storefront administrator client.

**The rule and its checks.** Three permanent requirements of `test-compatibility` bear
on a lane's timers:

- "A deployable domain's deal runs on every end-to-end run" binds every deployable
  domain: its scenario holds every storefront loop it depends on, previews a
  transition through a dry run where one exists, and advances it explicitly.
- "Scenarios hold shared services for the whole module" binds every module a compute
  pipeline lane selects to its lane's holds, taken as the lane's fixtures on the
  shared helpers, and ends "Every lane that holds MUST use the same mechanism."
- "Pipeline scenarios advance only by their own steps" binds scenarios in the VM and
  bare-metal lanes.

`docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then advance it
explicitly", states the hold rule for the compute lanes and lists the API-credit
storefront's loops in its table. The capability's companion records the gap under
"Current limits": the API-credit lane steps its storefront's chain probe and listing
seed and holds none of its loops.

Three source checks enforce the rule. `e2e-tests/tests/unit/test_scenario_holds.py`
refuses a pause or resume sent outside the hold helpers and fixtures, over every
scenario and helper source, the API-credit lane's included.
`e2e-tests/tests/unit/test_scenario_lane_holds.py` reads each lane's marker
expression from the `Makefile` and refuses a selected module whose resolved fixtures
lack one of its lane's holds; its table of lanes holds the VM and bare-metal
variables. `e2e-tests/tests/unit/test_scenario_cleanup_order.py` refuses a hold
released before a module's other cleanup, over the `vms` and `bare_metal` scenario
directories.

**Released.** No release carries the end-to-end harness: its image is a development
image in `manifests/release-components.json`, and the scenarios, their conftests and
the source checks ship in nothing.

## Decisions

### D1 — Every module the API-credit lane selects holds the lane's timers for the whole module

Each module `E2E_APICREDITS_MODULE` selects holds, from before its first stage until
its finaliser, the credits storefront's lifecycle loops and the lifecycle loops of
both lane registries. The holds are the lane's own fixtures, `storefront_loops_held`
and `registry_loops_held` in the lane's `conftest.py`, built on the shared helpers of
those names and taken with `usefixtures` ahead of every fixture that cleans up, so
that they are released after the module's other cleanup. A stage asserts a hold and
never pauses or resumes a service itself.

This is what the permanent text already asks. "Every lane that holds MUST use the same
mechanism" rules out a mechanism of this lane's own, and the deployable-domain
requirement already obliges the API-credit scenario to hold the loops it depends on.
The lane holds every timer its stages can meet, the registries' included, for the
reason the compute lanes do: lane time moves every registry's clock, and a loop no
author thought of is the one that races an observation. The storefront's hold is one
pause that covers all six loops, the per-site children of `capacity-events` among
them.

The lane has no other loop to hold. It runs no provisioning service, so it has no
fulfillment convergence, lease watchdog, event delivery or capacity-reservation
watchdog.

Rejected:

- **Holding the storefront's loops alone, for the deal module alone.** It leaves the
  payment module beside `payment-reconciliation` and both modules beside the
  registries' loops while lane time moves.
- **Holding only the loops a module is judged to depend on.** That judgement is what
  the compute lanes' rule replaced with a list per lane.
- **Stepping without holding**, as the deal module does today. A stepped cycle beside
  a running timer proves the cycle ran at least once, not that the stage caused what
  it then observes.

### D2 — The source checks hold the API-credit lane to the rule

`test_scenario_lane_holds.py`'s table of lanes gains `E2E_APICREDITS_MODULE` with the
two holds of D1, so a module the lane's marker expression selects without them fails
the check, naming the module and the hold, and a module that joins the lane later
comes under the rule with no second list to update.
`test_scenario_cleanup_order.py` gains the `apicredits` scenario directory, so a hold
released before a module's other cleanup fails there as it does in the compute lanes.
`test_scenario_holds.py` already reads the lane's sources and needs no change.

A rule held by review alone lapses with the next module added. The compute lanes'
rule is enforced from source for that reason, and one mechanism across lanes includes
its enforcement.

Rejected: a check of this lane's own. The two existing checks take a lane as a row of
a table.

### D3 — The storefront's startup test, its loop stop at shutdown, and how far "integration" reaches are `kit-owned-storefront-shell`'s

Three things about the API-credit storefront's own tests are not this change's:

- an integration test that runs the storefront's whole startup, so that a lifecycle
  route holds and steps loops the storefront's own startup started;
- stopping the storefront's loops when its lifespan ends, which that test needs and
  the storefront does not do
  (`domains/apicredits/storefront/src/apicredits_storefront/server.py`,
  `_stop_api_credit_services`);
- whether the storefront's integration modules that assemble an application of their
  own are rebuilt on the production application.

`kit-owned-storefront-shell` moves startup and executable assembly into kit for every
storefront, and whether every storefront stops its loops at shutdown is already a
question of its design. A startup test and a shutdown fix written here for one
storefront would be written against the code that change replaces. This change
therefore edits no storefront production code and no storefront test: it is confined
to the lane's scenarios, their conftest, the source checks and the permanent text of
the rule.

Rejected: keeping both halves in one change. What joined them was the storefront they
concern, and they share no file, no test level and no reviewer's question.

### D4 — The change is harness determinism's, not the extraction goal's

The change extracts nothing into kit and removes no domain-local copy of anything.
It makes one lane's scenarios deterministic, as the compute lanes' were made, so it
is filed under the change index's "Lesser goal — End-to-end harness determinism" and
owns no row of the roadmap's extraction goal.

### D5 — Nothing here needs a real host or a GPU

The lane is a Compose stack over the lane doubles and the dev chain, with no
provisioning service. The change touches neither the Ansible layer nor how an adapter
executes it, so no real-host run is owed, and no GPU is involved.

### D6 — No change gates this one

The routes, the canonical client's operations, the helpers, the registries'
administrator keys in the lane's profile and the source checks all exist. The work
`kit-owned-storefront-shell` took (D3) is not needed to hold the lane, and holding
the lane is not needed for it.

## Open Questions

Each is decided in this change's design session.

### Q1 — Which transitions the scenarios step under the hold

Held, a storefront loop runs only when a stage steps it. Both modules must step
`alkahest-chain-probe` and then `listing-seed` before discovery, whichever
alternative is taken: a held storefront judges Alkahest by the probe a stage last
stepped, and the payment module can no longer rely on the seed's timer. What is open
is everything after discovery. The buyer's own path needs no timer as the code reads:
negotiation is answered inside the buyer's requests, and settle verifies, issues and
delivers inside its request. Four transitions are then made by timers alone.

| Transition | Loop | Does a stage observe it today |
|---|---|---|
| The seller collects a delivered deal's escrow | `settlement-servicing` | No |
| A payment deal the buyer has not settled is advanced | `payment-reconciliation` | No; the buyer settles every deal the module opens |
| The listing follows the quota ledger after a sale | `capacity-events` | No |
| An idle negotiation is abandoned | `negotiation-watchdog` | No; no module leaves one idle |

- (a) **Step nothing further.** The modules prove what they prove now, with nothing
  racing them. No escrow is collected while a module runs:

  ```text
  deal module, held
    buy 3 credits            escrow A created, expires at T+3600; key delivered
    top up 3 credits         escrow B created, expires later
    lane time +3600          chain time is past both expiries
  module ends, holds released
    settlement-servicing     its next sweep meets A and B after their expiry
  ```

  The lane then leaves both escrows uncollected past their expiry on every run, and
  whatever a later sweep does with them happens outside any stage.
- (b) **Step `settlement-servicing` after each delivery in the deal module, and
  assert the collection** before lane time moves:

  ```text
  buy 3 credits              key delivered
  step settlement-servicing  answers the obligations it serviced
  read the deal's settlement the seller's collection is recorded
  ```

  The lane's deal then ends with the seller paid, by a stage, where today that
  depends on which sweeps happened to run. The payment module steps nothing further
  unless a run shows one of its stages waiting on a timer.
- (c) **(b), and a stage for each of the other three**: step `capacity-events` after
  a sale, previewing it by its dry run first, and assert the listing's remaining
  quantity; leave a payment deal unsettled and step `payment-reconciliation`; leave a
  negotiation idle past its timeout on lane time and step the watchdog. This is new
  end-to-end coverage of behaviour the storefront's own tests hold today
  (`domains/apicredits/storefront/tests/integration/test_payment_settlement.py`,
  `domains/apicredits/storefront/tests/integration/test_lifecycle_status.py`,
  `domains/apicredits/storefront/tests/unit/test_lifecycle_routes.py`), and it
  lengthens the lane.

Recommended: (b). It turns the one transition the lane's deal already depends on
into a stage and adds no coverage beyond what today's timers do unobserved. It would
move to (a) if a run shows collection needs more than one cycle or a state the lane
cannot reach deterministically, with the uncollected escrows recorded as a limit.
(c)'s stages are worth adding only if a defect reaches the lane that the storefront's
own tests missed.

None of this is confirmed by a run. That a held lane's buy completes without a
timer, that collection completes in one servicing cycle, and what a sweep does with
an escrow past its expiry are read from the code.

### Q2 — Where the shared hold helpers are said to live

The helpers this lane's fixtures are built on are in
`e2e-tests/tests/e2e/roles/helpers/compute_deal.py`, whose docstring says that what
lives there is the compute family's. The API-credit deal module imports
`advance_storefront` from it today, and D1 adds the two hold helpers. The storefront
and registry controls take nothing of the compute family; the provisioning controls
and the lease view beside them do.

- (a) **Leave them and correct the module's description**: the storefront and
  registry loop controls are every lane's, the provisioning controls the compute
  family's. One docstring changes.
- (b) **Move the storefront and registry controls to a helper module of their own**,
  which every lane's conftest imports. Forty-eight files under `e2e-tests/tests`
  import `compute_deal`, `test_scenario_holds.py` names the helpers' file, and
  `deterministic-tests.md` cites it.

Recommended: (a). The mechanism is already one, and (b) moves it for the sake of a
file name.

### Q3 — Provisional answers

So that the design session starts from a whole picture, the answers the
recommendations above imply:

- **Requirements.** This change's delta modifies "Scenarios hold shared services for
  the whole module" as D1 and D2 settle it. Under Q1 (b), "Pipeline scenarios advance
  only by their own steps" is modified to bind every pipeline lane whose modules hold
  their lane's timers, the API-credit lane among them, with a scenario for the
  seller's collection made by a step. "A deployable domain's deal runs on every
  end-to-end run" is not modified: the API-credit scenario comes to meet it.
- **Verification levels.** The holds and steps are proven by the lane itself on a
  pipeline run. The source checks' new rows are unit tests of the harness, each with
  the refusing case the compute lanes' rows have.
- **Cadence.** One implementation session: the conftest fixtures and the modules'
  `usefixtures`, the steps of Q1, the two source-check rows, then a lane run.

## Verification

The acceptance is the API-credit lane passing with both modules held, and the source
checks failing for a module of the lane without a hold. Nothing is proven on a real
host (D5), and nothing about the storefront's startup or shutdown is proven here
(D3).

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 every module the API-credit lane selects holds the lane's timers | `openspec/specs/test-compatibility/spec.md`, "Scenarios hold shared services for the whole module"; `openspec/specs/test-compatibility/architecture.md`, "Current limits"; `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then advance it explicitly"; `docs/development/TESTING.md`, "System Integration Tests (End-to-End)" |
| D2 the source checks hold the lane to the rule | `openspec/specs/test-compatibility/spec.md`, the same requirement's scenarios; `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then advance it explicitly" |
| D3 the startup test, the loop stop at shutdown and the reach of "integration" are `kit-owned-storefront-shell`'s | None: the change index records which change owns the work while both are open |
| D4 the change is harness determinism's | None: the change index's campaign records it |
| D5 no real host or GPU | None: `docs/development/TESTING.md` already describes the lane's stack |
| D6 no change gates this one | None: the change index's "Depends on" records it |
