## Why

Three storefronts carry the same shell. Each has its own route set over the same core
request and response models — listings, negotiate, negotiations, settle, system, and
hosted-settlement controllers (1,370 lines in the VM storefront, 1,093 in API credits,
`api.py` at 863 in bare metal) — its own executable assembly (`server`, `startup`,
`container`, and configuration loading: 1,978, 1,083, and 680 lines), its own health
and system service. The timer-loop lifecycle, which VM alone carried as a 420-line
`lifecycle.py`, is extracted ahead of this change by `kit-owned-storefront-loop-lifecycle`. Core already owns the shell's
foundation — `app_composition`, `domain_registry`, `domain_plugins`, `app_lifecycle` —
and the provisioning service already shows the target shape: one executable that
composes adapter bundles, where an adapter is codecs and hooks, not a second server.

The duplication is the cost the kit extractions exist to remove. A defect in one copy
of the settle route stays live in the other two; a cross-cutting change such as the
pause-and-step convention `deterministic-tests.md` makes repository-wide has to be built once per
domain; and a fourth compute domain would begin by copying a shell.

## What Changes

- Move the storefront route set into kit: listing, negotiation, settlement, system,
  and hosted-settlement routes over the core models, dispatching to injected domain
  hooks. A domain contributes codecs and the per-route hooks it already contributes to
  the negotiation and settlement kits; it contributes no controller.
- Move executable assembly into kit: one composition root that loads the frozen
  domain registry, assembles the container, applies the middleware set, mounts the
  shared routes and each contribution's extra routes, and runs the lifespan. A domain
  storefront becomes a contribution plus an entry point.
- Move the health and system service into kit, and have the kit composition root
  own the loop controller `kit-owned-storefront-loop-lifecycle` extracts, so a domain
  supplies its loops and timings rather than registering them itself.
- Compose all three domains onto the kit shell and remove every domain-local copy in
  this change, per the extraction rule.
- Record, per concern, where the three copies already diverged and which behavior was
  chosen.
- Take three small leftovers of `kit-owned-negotiation-runtime`, archived 2026-12-11:
  - The kit negotiation runtime answers `no_floor_price` by matching a domain's error
    message: its opening (`_plan_opening` in
    `kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`) looks for
    `price-less` or `default_min_price`, a seller configuration key the VM and
    API-credit pricing modules name in their messages. Move the classification into
    each domain's `evaluate_round` hook, so the kit reads no domain text, and keep the
    refusal string.
  - The VM and API-credit negotiation adapters import `stage_event` inside functions:
    `_place_capacity_hold` and `build_vm_negotiation_runtime`
    (`domains/vms/storefront/src/market_storefront/negotiation_runtime.py`) and
    `build_api_credit_negotiation_runtime`
    (`domains/apicredits/storefront/src/apicredits_storefront/negotiation_runtime.py`).
    Move each to module level, as the bare-metal adapter has it, or record why it
    cannot move.
  - Rename what still carries the deleted `sync_negotiation` module's name: a
    docstring in
    `domains/vms/negotiation/src/arkhai_vms_negotiation/rl/torch_arkhai_strategy.py`,
    one in `domains/vms/storefront/tests/unit/test_extract_initial_price.py`, and the
    VM and API-credit storefronts' `test_sync_negotiation*` test files with their
    importers. Make `test_migrated_storefront_wheels_require_negotiation_runtime`
    (`domains/apicredits/tests/test_distribution.py`) cover bare metal's storefront
    wheel, which requires the kit too.
- Take three small leftovers of `kit-storefront-composition-seam`, archived 2026-12-11:
  - The kit's own watchdog loop has no production caller: every storefront runs
    `sweep_stale_negotiations` from a step under the loop controller. Remove
    `run_negotiation_watchdog`
    (`kit/storefront/src/market_storefront_kit/negotiation_watchdog.py:171-242`), the
    two `NegotiationWatchdogPolicy` fields only it reads, `initial_delay_seconds` and
    `log_loop_start` (`negotiation_watchdog.py:46-47`), the API-credit storefront's
    setting of `log_loop_start`
    (`domains/apicredits/storefront/src/apicredits_storefront/lifecycle_steps.py:126`),
    the loop's export (`kit/storefront/src/market_storefront_kit/__init__.py:60`,
    `:112`), and the four tests that drive it
    (`kit/storefront/tests/unit/test_negotiation_watchdog.py:219-311`).
  - The kit's eager chain factory has no production caller: every storefront root
    hands `alkahest_client_constructor` to the Alkahest chain probe. Remove
    `build_alkahest_clients`
    (`kit/storefront/src/market_storefront_kit/alkahest_clients.py:103-152`), its export
    (`__init__.py:7`, `:104`), and the three tests that drive it
    (`kit/storefront/tests/unit/test_alkahest_clients.py:32`, `:67`, `:137`), with
    whatever `design.md`'s question on the Alkahest lifespan seam settles for the
    constructor.
  - `build_storefront_lifespan` imports `asynccontextmanager` inside the function
    (`kit/storefront/src/market_storefront_kit/composition.py:125`) with no recorded
    reason. Move it to module level.
- Take the API-credit storefront's module getter from
  `bare-metal-and-credits-domain-stacks`, archived 2026-12-11 (its `tasks.md`, section
  4a). The API-credit storefront's `ListingService.publish_from_quota` reads its domain
  contract from the module getter `get_market_domain_contract()` three times on each call
  (`domains/apicredits/storefront/src/apicredits_storefront/services/listing_service.py`;
  the getter is in `domain_runtime.py` beside it), and its constructor takes no contract.
  `market-composition`'s "Cross-cutting storefront runtime is kit-owned" says a runtime
  does not discover a contract through module-global state, and the VM storefront has no
  such getter, which `test_vm_storefront_constructs_contract_only_in_domain_contribution`
  (`domains/vms/storefront/tests/unit/test_architecture_imports.py`) holds. Bare metal's
  two fallbacks to its own getter are `unify-vm-and-bare-metal-storefronts`'s, which
  deletes them (its D11). Owed here: the service takes the contract its composition root
  builds (`domains/apicredits/storefront/src/apicredits_storefront/server.py`), and the
  getter has no caller below that root.
- Take the API-credit storefront's half of `apicredits-end-to-end-lane`, split on
  2026-12-11; the rest of that change is `hold-the-api-credit-lane-timers`.
  - No test runs the API-credit storefront's whole startup. Five integration modules
    build the storefront's own application and run its lifespan over a migrated
    database through `StorefrontClient`, and all five take one fixture that replaces
    the startup tasks with a no-op and the capacity runtime with a fake
    (`domains/apicredits/storefront/tests/integration/test_alkahest_release_conditions.py`,
    whose fixture `test_store_open.py`, `test_time_controls.py`,
    `test_exact_retries.py` and `test_registry_dispute_authorities.py` import).
    `test_lifecycle_status.py` beside them calls the storefront's own startup tasks
    and does not run the lifespan. Owed here: an integration test, through the
    lifespan and the canonical client, in which the storefront's own startup starts
    the loops, a lifecycle route holds them and steps one, and startup completes
    with the credits service unreachable. The quota authority is doubled at the HTTP
    boundary (`domains/apicredits/storefront/tests/site_authority.py`) and reaches
    the application through its composition seams (`ApiCreditCompositionSeams` in
    `domains/apicredits/storefront/src/apicredits_storefront/server.py`), not by
    replacing a module's name.
  - The API-credit storefront stops no loop when its lifespan ends
    (`_stop_api_credit_services` in `server.py`), so that test would leave loop tasks
    running. This is the API-credit case of `design.md`'s question on whether every
    storefront stops its loops at shutdown, and what that question settles is built
    here.
  - How far "integration" reaches for the storefront's existing modules. Seven
    assemble a `FastAPI()` of their own from production routers and the production
    admission core: `test_trading_pause_api.py`, `test_administrator_reach.py`,
    `test_exact_selection_api.py`, `test_force_accept_api.py`,
    `test_payment_settlement.py`, `test_credits_buy_selection.py` and
    `test_credits_negotiate_cli.py`, under
    `domains/apicredits/storefront/tests/integration/`. Recommended: the narrow
    reading. Require the startup proof above and leave the seven as they are,
    recorded as a gap the shared route set closes when it replaces the routers they
    assemble. Rebuilding them on the production application before startup moves
    into kit would be done twice.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `market-composition`: the storefront shell — route set, executable assembly,
  health, and timer-loop lifecycle — is kit-owned and composed by every domain.

## Non-Goals

- Do not merge the compute-family domains into one storefront or one contribution.
  `unify-vm-and-bare-metal-storefronts` (Goal 3) does that; this change extracts what
  every domain duplicates today, API credits included.
- Do not extract the listing lifecycle, fulfillment convergence, authentication
  middleware, or persistence residue — sibling changes own those.
- Do not change any wire contract; the shared routes serve the same paths, models,
  and authentication as the copies they replace.

## New paths

The paths this change creates, each marked possible where its design decides whether it does:

- `domains/compute/storefront` (possible)

## Impact

- Code: every domain storefront's `controllers/`, `server.py`, `startup.py`,
  `container.py`, and `services/system_service.py`, and VM's binding of the kit loop
  controller; `kit/storefront` gains the shell.
- Tests: three domains' controller and startup suites collapse into kit suites plus
  per-domain contribution conformance.
- Deployment: entry points and images for each storefront point at the kit
  composition root with the domain's contribution installed.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md` — role map and package layers.
- [x] Existing subsystem specification — `openspec/specs/market-composition/spec.md`.
- [ ] `docs/guidance/repository/deterministic-tests.md` — the loop table already names the kit loop
      controller once `kit-owned-storefront-loop-lifecycle` lands; re-confirm.
- [ ] New subsystem specification

### Knowledge to promote

- The storefront route set, executable assembly, and health are kit-owned, and the
  kit composition root owns the loop controller; a domain contributes codecs, hooks,
  and timings —
  `openspec/specs/market-composition/spec.md`.

## Dependencies and Related Changes

- Builds on the seam `kit-storefront-composition-seam` (archived 2026-12-11)
  established and on the extraction rule, `market-composition`'s "An extracted concern
  leaves no domain-local implementation", and depends on the negotiation, settlement,
  and capacity/publication kits, whose hooks the shared routes dispatch to.
- Depends on `kit-owned-storefront-loop-lifecycle`, carved out of this change, for the
  kit loop controller and lifecycle route service.
- Took three small code leftovers from `kit-owned-negotiation-runtime` when it was
  archived as delivered on 2026-12-11; "What Changes" lists them.
- Took three small code leftovers from `kit-storefront-composition-seam` when it was
  archived as delivered on 2026-12-11; "What Changes" lists them.
- Took the API-credit storefront's module getter from
  `bare-metal-and-credits-domain-stacks` when it was archived as delivered in part on
  2026-12-11; "What Changes" states it.
- Took the API-credit storefront's half of `apicredits-end-to-end-lane` when it was
  split on 2026-12-11; "What Changes" states it. `hold-the-api-credit-lane-timers`
  holds the lane's timers; it neither waits for this change nor is waited for.
- Sequenced first of the three follow-on extractions:
  `kit-owned-listing-and-fulfillment-lifecycles` and
  `kit-owned-storefront-auth-and-persistence` land as contributions to this shell.
- `unify-vm-and-bare-metal-storefronts` took the reduction of bare metal's `runtime.py`
  and `server.py` from `bare-metal-and-credits-domain-stacks` (archived 2026-12-11) on
  2026-11-27. It makes one compute storefront
  serve VM and bare metal and deletes bare metal's own routes, runtime and server, and
  it is recorded as waiting on this change. Whether it lands after this change, before
  it, or between this change's route set and its executable assembly is settled in
  that change's design session, not here; landed first, this change composes two
  storefronts.
