# Design: kit-owned-storefront-shell

> **Owed before this design is settled: reverification against
> [`establish-shared-sdk-contract`](../establish-shared-sdk-contract/design.md)**,
> which on 2026-12-28 took part of this change. Each storefront's routes are declared in that
> storefront's own OpenAPI specification and built from it, and its client is generated
> from it. So there is no shared route contract table and no binder (D2), and where the
> table lives, which admission form routes use and how a contribution declares its own
> routes (Q2, Q3, Q4) are answered. This change keeps the kit's route services, the contracts
> carve-out (D4, Q1), the convergence of behaviour (D8, D13, Q5), assembly and the status
> service. `contract-driven-authenticated-routing`, which the text below names, was absorbed
> by that change and is removed.

## Context

**What the kit owns.** `kit/storefront` builds every storefront's application from a
`StorefrontComposition`: the frozen registry, one binding and its contract, the
application's configuration, three service hooks (`build`, `start`, `stop`) and a
route contribution of routers, an admission core and extra unauthenticated paths
(`kit/storefront/src/market_storefront_kit/composition.py`). Its lifespan calls the
service hooks and holds what `build` returns on the application's state, and
`build_composed_storefront_app` wraps the application in the admission core
(`install` in `kit/authenticated-requests/src/market_authenticated_requests/inventory.py`).
The kit also owns the loop controller (`lifecycle.py`, `StorefrontLoopController`) and
framework-free route services for the lifecycle controls, time, the trading pause,
the stage-event read and the negotiation controls (`lifecycle_routes.py`,
`time_controls.py`, `trading_pause.py`, `deal_control_routes.py`). The settlement,
capacity, pool-override and contact-exchange kits own the route services for their
own controls (`kit/settlement-runtime/src/market_settlement_runtime/admin_routes.py`,
`kit/capacity-publication/src/market_capacity_publication/admin_routes.py`,
`kit/pool-overrides/src/market_pool_overrides/route_service.py`,
`kit/contact-exchange-storefront/src/market_contact_exchange_storefront/introduction_routes.py`).
No kit defines a router for the listing, negotiation, settlement or system routes;
the deal-servicing kit ships one for the deal lifecycle routes.

**Two storefronts remain.** The VM storefront
(`domains/vms/storefront/src/market_storefront/`, 22,870 lines) and the API-credit
storefront (`domains/apicredits/storefront/src/apicredits_storefront/`, 9,164 lines).
Bare metal's storefront program is a third, which
`unify-vm-and-bare-metal-storefronts` deletes (its D10 and D11).

**The routes they share.** The API-credit storefront serves 27 routes, 26 of them on
paths the VM storefront also serves. The VM storefront serves 51 from its own
controllers and mounts the deal-servicing kit's lifecycle router beside them.

| Family | Shared paths | Only the VM storefront | Only the API-credit storefront |
|---|---|---|---|
| Listings | list, read, pause, resume, close | create, refund, claim, reclaim, arbitrate, evaluate-negotiate | publish from quota |
| Negotiate | open, continue | | |
| Negotiations | list, read, advance, force-accept | | |
| Settlement | settle, settle status, settle wait, refund | verify, evaluate-settle | |
| System | `/health`, system health, system status, system events | | |
| Lifecycle, time, trading pause | pause, resume, run-cycle and dry-run of a loop; set time; pause and resume trading | | |
| Administration, deals, introductions, lease reports | | identity rotation, status and retirement; deal interrupt; introduction payload delete; projection refresh; capacity released; reservations; pool overrides; heartbeat; three introduction routes; lease report | |

The seven shared paths of the last shared row bind kit route services already. The
nineteen of the first five rows are bound by controllers of each storefront's own.

**The paired modules.** Line counts, and for the pairs compared the number of
non-blank lines that are identical once the package name is normalised, which is a
rough measure and not a diff.

| Module | VM | API credits | Identical |
|---|---|---|---|
| `controllers/listings_controller.py` | 460 | 185 | 123 |
| `controllers/negotiate_controller.py` | 265 | 266 | 169 |
| `controllers/negotiations_controller.py` | 185 | 166 | 131 |
| `controllers/settle_controller.py` | 428 | 230 | 84 |
| `controllers/system_controller.py` | 96 | 107 | 63 |
| `services/system_service.py` | 440 | 119 | 63 |
| `server.py` | 711 | 478 | |
| `startup.py` | 301 | 80 | 28 |
| `container.py` | 157 | 126 | 42 |
| `admission.py` | 255 | 192 | |
| `lifecycle_steps.py` | 445 | 372 | 107 |

**Where the copies answer differently.** Found by comparing the negotiate and system
controllers, the route declarations and the listing close, pause and resume handlers;
the rest of the listing controllers and the negotiation and settlement controllers
are not yet compared line by line.

- An invalid proposal amount: the VM storefront maps `NegotiationAmountError` to 400
  with `invalid_proposal_amount`, at open and at continue; the API-credit storefront
  has no such mapping.
- An accept whose settlement selection differs from the one pinned at opening: the
  API-credit storefront's controller refuses it with 409; the VM storefront's does
  not check there.
- A response that fails its model: the API-credit storefront catches the failure of
  `NegotiateNewResponse`, logs it and answers 500 with the error; the VM storefront
  lets it escape to the framework.
- System status: the VM storefront answers `VmSystemStatusResponse`, a subclass of
  core's `HealthResponse`, and admits the administrator and service roles; the
  API-credit storefront answers `HealthResponse` and admits the administrator alone.
- A listing's close and resume, described below.
- The buyer's settle status: the VM storefront reads a settlement job by the
  reference and nothing else; the API-credit storefront reads issuance progress by
  the reference and otherwise takes the reference as a negotiation ID
  (`settle_status` in each `controllers/settle_controller.py`). The administrator's
  settle wait resolves a reference one way in both, through the settlement kit's
  `SettlementLookup`.

**A listing's close, pause and resume.** `kit/capacity-publication` owns the
mechanics: `PublicationRuntime.close` and `reopen` take who acts, the seller or
reconciliation (`kit/capacity-publication/src/market_capacity_publication/publication.py`),
and the pause is a flag on core's listing row (`set_listing_paused` in
`core/storefront/src/core_storefront/sqlite_client.py`). Each storefront writes the
sequence around them, on the same three paths and operations and over the same core
response models.

- The VM storefront's resume clears the pause and then reopens a listing its seller
  closed, refuses with 409 `listing_closed_by_reconciliation` one that reconciliation
  closed, and republishes an open one. Its close answers 503
  `listing_close_incomplete` when the database cannot be written, for the seller to
  retry (`pause_listing`, `resume_listing` and `close_listing` in
  `domains/vms/storefront/src/market_storefront/controllers/listings_controller.py`;
  `reopen_order` and `close_order` in `services/publication_service.py`).
- Bare metal's program holds the same sequence in a framework-free module over the
  kit (`close_listing_as_seller`, `pause_listing` and `resume_listing` in
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/listing_controls.py`).
- The API-credit storefront's resume clears the pause and calls the kit's `publish`
  on the stored row, whatever the listing's status (`resume_listing` in
  `domains/apicredits/storefront/src/apicredits_storefront/controllers/listings_controller.py`).
  `publish` does not read or change the local status, and a publish request carries
  no status, so a registry replaces the document it holds and keeps the listing
  closed (`publish_listing` in `core/registry/src/core_registry/api/listing_routes.py`).
  For a closed listing the result is: it stays closed locally and at every registry;
  each registry's record becomes `published` against a closed listing, which the
  next capacity reconciliation's convergence pass reads as diverged and answers with
  another close; and the route answers 200, "Listing resumed and published to
  registry". The API-credit storefront has no route that reopens a listing its
  seller closed, and none that refuses to resume one reconciliation closed.
- The API-credit storefront's close answers 400 for a `ValueError` and 500 for every
  other failure, a database that cannot be written among them (`close_listing`
  beside it).
- An exact retry of a close is declared `RECORDED` by both compute storefronts and
  `RERUN` by the API-credit storefront, whose declaration says a seller's close is
  terminal there. Pause and resume are `RECORDED` in all three.

`storefront-publication`'s "A seller's close is durable" has a seller able to reopen
a listing they closed and a resume of a reconciliation close refused with a conflict
naming the reason, and its "Registries converge on each listing's local status" has
a seller's close that fails locally reported as retryable. `marketplace-v0.4.0`
carries the API-credit storefront with the behaviour described.

**How a route's contract is declared.** A contract is a route's method, path, signed
operation, the resource a request binds, the roles it admits and how an exact retry
is resolved (`docs/guidance/engineering/implementation.md`, "Route contracts and
their HTTP binding").

- The typed client states each operation and resource as literals in each method
  (`core/storefront-client/src/storefront_client/client.py`).
- The VM storefront declares each route inline, as a dependency on the route
  (`admission` in `domains/vms/storefront/src/market_storefront/admission.py`).
- The API-credit storefront declares them in one mapping by operation (`ROUTES` in
  `domains/apicredits/storefront/src/apicredits_storefront/admission.py`), and each
  route names its operation.
- Bare metal's program declares them in a route table with each route's endpoint
  (`STOREFRONT_ROUTES` in
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/api.py`) and builds
  its routers from the table.
- Three contracts are declared once for both sides. The settle, settle status and
  refund routes are in `core/storefront-client/src/storefront_client/settlement_routes.py`,
  which the client and all three storefronts bind from. The deal lifecycle routes are
  a table in a contracts kit
  (`kit/deal-lifecycle-contracts/src/market_deal_lifecycle_contracts/routes.py`), which
  its client and the deal-servicing kit's router factory read
  (`create_lifecycle_router` in `kit/deal-servicing/src/market_deal_servicing/routes.py`).
  The pool-override routes are in their kit
  (`kit/pool-overrides/src/market_pool_overrides/contract.py`), the reference instance
  `docs/guidance/repository/production-code.md` names.

Each of these declarations has a row type of its own: `SettlementRoute`,
`PoolOverrideRoute`, the lifecycle table's mappings, the API-credit storefront's
`Declaration` and bare metal's `StorefrontRoute`.

**The admission core admits in two forms, and an application uses one.** In the
request-dependency form each route carries its declaration (`RouteAdmission`) or a
contract that binds each request (`ContractAdmission`,
`kit/authenticated-requests/src/market_authenticated_requests/dependency.py`). In the
middleware form the application is installed with a `RouteTable` that resolves every
request (`routes.py` beside it), as the provisioning service and the site kit are.
`install` refuses an application installed with a table in which a route also admits
through a dependency. Every storefront is in the request-dependency form, the
deal-servicing kit's router included.

**What each root assembles around the kit's application.**

- An Alkahest client policy and chain probe (`_alkahest_client_policy` and
  `_build_alkahest_chain_probe` in each `server.py`). The VM storefront requires a
  wallet address and a key, the API-credit storefront a key.
- Its services, built into module-level variables that its controllers and services
  read: `container.py` in each, read through 124 references in 24 modules of the VM
  storefront and 74 in 17 of the API-credit storefront. The kit's own accessor for
  what the lifespan holds, `get_storefront_container`, is used by bare metal's
  program alone.
- Its registry. The VM storefront discovers contributions and applies the operator's
  `[[storefront_domains]]` selection (`storefront_domain_registry` in
  `utils/config.py`). The API-credit storefront builds a one-registration registry
  directly (`build_api_credits_storefront_registry` in `server.py`) and registers no
  storefront contribution entry point.
- Its loops. The VM storefront holds one module-level controller
  (`domains/vms/storefront/src/market_storefront/lifecycle.py`) and starts its loops
  in its startup tasks. The API-credit storefront creates a controller when its
  services start and starts its loops in its startup tasks.
- Its time source and its `serve` command (`run_serve` in each `server.py`).

**Shutdown.** Bare metal's program awaits `stop_loops()` when its lifespan ends. The
API-credit storefront calls `clear_loops()`, which cancels the loop tasks and does
not wait for them (`clear_lifespan_state` in its `container.py`). The VM storefront's
stop hook neither cancels nor stops its loops (`_stop_vm_services` in `server.py`);
only its test reset does. A VM loop cycle can therefore run on after the lifespan has
dropped the services it reads.

**`core/storefront` is a composition the kits import.** The package is recorded as
the storefront role's composition under a core path
(`docs/development/ARCHITECTURE.toml`, its override row), so a kit that imports it
depends upward. Four exception rows excuse that edge for `kit/storefront`,
`kit/capacity-publication` and the two compute vocabulary packages, and a row is
deleted only when every import it excuses is gone. What they import:

- `kit/capacity-publication`: the publication runner, the registry publication
  helpers, the concrete `AggregateCapacityClient`, which it constructs, the
  projection cache classes, `SellerClosedListingError` from the persistence client,
  and a system model;
- `kit/storefront`: the application builder and its OpenAPI helper, the domain
  registry, the background-task starter, the admission constants, and wire models;
- both vocabulary packages: `PublicationSource`
  (`domains/vms/domain/src/arkhai_vms/storefront_adapter.py`,
  `domains/bare_metal/src/arkhai_bare_metal/storefront_adapter.py`).

The modules those imports reach are about 3,700 of the package's 12,283 lines:
`publication_sources.py`, `capacity.py`, `aggregation.py`, `site_projections.py`,
`publication_runner.py`, `registry_publication.py`, `domain_registry.py`,
`app_startup.py`, `app_composition.py`, `openapi.py`, `admission.py` and `models/`.
Beyond the standard library and pydantic, none imports more than core, the identity
kit, the admission core kit, the process time source and, for the registry,
`market_resource_pools_contracts`. About 150 files across the tree import
them, tests included: about 50 in the VM storefront, about 20 each in bare metal's
and the API-credit storefront, and 15 in the two kits. The persistence client
(`sqlite_client.py`, 4,091 lines), the migrations and the identity authority are not
among them.

**The compute storefront lives under one domain.** The VM storefront's package is
`market_storefront`, under `domains/vms/storefront`, and its distribution declares the
bare-metal vocabulary and the bare-metal storefront wheel without importing either,
so that one image installs both contributions. Two scope exception rows in
`docs/development/ARCHITECTURE.toml` excuse that, and
`test_vm_storefront_imports_no_bare_metal_composition`
(`domains/vms/storefront/tests/unit/test_architecture_imports.py`) holds the package
to declaring and not importing.

**Alkahest clients.** `kit/storefront` holds the Alkahest client policy and
constructor (`alkahest_clients.py`) and so declares the Alkahest kit and its SDK,
under a scope exception row whose owner is `move-escrow-into-alkahest`. Every root
hands the constructor to the Alkahest kit's chain probe. Two things in the area have
no production caller: the kit's eager factory `build_alkahest_clients`, and
`core/storefront/src/core_storefront/app_lifecycle.py`, whose callbacks carry a field
of that name.

**The API-credit storefront's tests.** Five integration modules build the
storefront's own application and run its lifespan over a migrated database through
`StorefrontClient`, and all five take one fixture that replaces the startup tasks
with a no-op and the capacity runtime with a fake
(`domains/apicredits/storefront/tests/integration/test_alkahest_release_conditions.py`,
whose fixture `test_store_open.py`, `test_time_controls.py`, `test_exact_retries.py`
and `test_registry_dispute_authorities.py` import). `test_lifecycle_status.py` beside
them calls the storefront's own startup tasks and does not run the lifespan. Seven
more assemble a `FastAPI()` of their own from production routers and the production
admission core: `test_trading_pause_api.py`, `test_administrator_reach.py`,
`test_exact_selection_api.py`, `test_force_accept_api.py`,
`test_payment_settlement.py`, `test_credits_buy_selection.py` and
`test_credits_negotiate_cli.py`. No test runs the storefront's whole startup.

**Small things in the code this change takes** (D9).

- The kit negotiation runtime answers `no_floor_price` by matching a domain's error
  message: `_plan_opening`
  (`kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`) looks for
  `price-less` or `default_min_price`, a seller configuration key the VM and
  API-credit pricing modules name in their messages.
- The VM and API-credit negotiation adapters import `stage_event` inside functions:
  `_place_capacity_hold` and `build_vm_negotiation_runtime`
  (`domains/vms/storefront/src/market_storefront/negotiation_runtime.py`) and
  `build_api_credit_negotiation_runtime`
  (`domains/apicredits/storefront/src/apicredits_storefront/negotiation_runtime.py`).
  Bare metal's adapter imports it at module level.
- The name of the deleted `sync_negotiation` module survives in a docstring in
  `domains/vms/negotiation/src/arkhai_vms_negotiation/rl/torch_arkhai_strategy.py`,
  one in `domains/vms/storefront/tests/unit/test_extract_initial_price.py`, and the
  VM and API-credit storefronts' `test_sync_negotiation*` test files with their
  importers. `test_migrated_storefront_wheels_require_negotiation_runtime`
  (`domains/apicredits/tests/test_distribution.py`) does not cover bare metal's
  storefront wheel, which requires the kit too.
- The kit's own watchdog loop, `run_negotiation_watchdog`
  (`kit/storefront/src/market_storefront_kit/negotiation_watchdog.py`), has no
  production caller: every storefront runs `sweep_stale_negotiations` from a step
  under the loop controller. Two `NegotiationWatchdogPolicy` fields, `initial_delay_seconds`
  and `log_loop_start`, are read by that loop alone, and the API-credit storefront
  sets the second (`lifecycle_steps.py`).
- `build_storefront_lifespan` imports `asynccontextmanager` inside the function
  (`composition.py`).
- The API-credit storefront's `ListingService.publish_from_quota` reads its domain
  contract from the module getter `get_market_domain_contract()` three times on each
  call (`domains/apicredits/storefront/src/apicredits_storefront/services/listing_service.py`;
  the getter is in `domain_runtime.py` beside it), and its constructor takes no
  contract. `market-composition`'s "Cross-cutting storefront runtime is kit-owned"
  says a runtime does not discover a contract through module-global state, and the VM
  storefront has no such getter, which
  `test_vm_storefront_constructs_contract_only_in_domain_contribution` holds. Bare
  metal's two fallbacks to its own getter go with its program.
- The administrator's negotiation list parses its buyer filter in one body copied
  into each storefront's route
  (`domains/vms/storefront/src/market_storefront/controllers/negotiations_controller.py`,
  `domains/apicredits/storefront/src/apicredits_storefront/controllers/negotiations_controller.py`,
  and bare metal's `api.py`): `buyer_scheme` and `buyer_identifier` are supplied
  together or the request is refused with 422, as is a pair that forms no identity.
  The copies differ in one answer: for a pair that forms no identity the VM
  storefront's detail is the error's own text, and the API-credit storefront's is
  `invalid buyer principal`.

**Released.** `marketplace-v0.4.0` is the newest release tag. It carries the
`storefront` and `bare-metal-storefront` images and, as distributions,
`arkhai-core-storefront`, `arkhai-core-storefront-client`, `arkhai-kit-storefront`,
`arkhai-kit-capacity-publication`, `arkhai-vms-storefront` and
`arkhai-apicredits-storefront`. The API-credit storefront has no image and no chart.
The VM storefront's projection refresh route and its client method are in that
release.

**Neighbouring changes.** `unify-vm-and-bare-metal-storefronts` makes one compute
storefront serve both compute domains and is recorded as waiting on this change.
`contract-driven-authenticated-routing` proposes that every authenticated route of
every authority be declared in a route contract table and served in the middleware
form. `move-settle-out-of-core` proposes retiring the settle, settle status and
refund routes in favour of the lifecycle routes, behind `move-escrow-into-alkahest`.
`compose-one-alkahest-fulfillment-step` composes one Alkahest fulfillment step for
every storefront and adds no route; a listing's close, pause and resume routes are
this change's (D13). `own-settlement-evidence-in-kit` puts every storefront's
settlement evidence in one kit-owned store and states which package declares a
table every storefront holds. `hold-the-api-credit-lane-timers` holds the API-credit lane's
timers and edits no storefront code.

## Decisions

### D1 — The change covers the two storefronts that remain

The route set, the assembly and the status service are extracted from the VM
storefront and the API-credit storefront, and both are composed onto the result with
no copy left in either. Goal 4's completion test names those two: API credits and the
compute storefront each run a full deal through a composed storefront, with no
domain-local copy of an extracted concern.

Bare metal's storefront program is not composed onto the kit's routes and none of it
is moved. `unify-vm-and-bare-metal-storefronts` deletes its routes, runtime and
server (its D11). Here it is edited only where a kit signature it calls changes, so
that it keeps running until then, and the requirement "An extracted concern leaves no
domain-local implementation" is restated over the storefronts that remain. The
bare-metal fulfillment routes are decided with the program that will serve them, in
that change. They have no typed client: the bare-metal buyer package calls them
through a hand-built transport
(`domains/bare_metal/buyer/src/arkhai_bare_metal_buyer/fulfillment.py`), and their
response models are in the bare-metal storefront's package. A typed client for them
and where its closed response models live are `buyers-use-the-storefront-client`'s
to settle.

Bare metal's program stays useful as a reference: it awaits its loops at shutdown,
builds its routers from a table, and reads its services from what the kit's lifespan
holds.

Rejected:

- Composing bare metal's program onto the kit's routes on the way. Its routes would be
  rewritten for a program that is going.
- Waiting for the unification, so that only the compute storefront and API credits
  exist when this change starts. The unification is recorded as waiting on this
  change, and its dispatch from a record's binding to a registration is built once on
  the routes this change binds.

### D2 — One route contract table, kit route services and one binder

Every route the storefronts that remain serve is declared in a route contract table:
its method, path, signed operation, the resource a request binds, the roles it
admits and how an exact retry is resolved, each stated once and with no default. The
kit owns the table for the shared routes and a framework-free route service for each
family. One binder builds a router from a table and the route services, and a
composition mounts what the binder builds. The typed client builds its requests from
the same table, so the client and the storefront cannot disagree about a route.

A storefront keeps no controller for a shared route. What a domain contributes to a
shared route is a hook the route service calls: its codecs, its listing and settle
services, its status sections.

This takes the storefronts' share of `contract-driven-authenticated-routing`:
declaring every authenticated route of the storefronts that remain in a table. That
change keeps the registry and deal-servicing, and the retirement of the
request-dependency form, its unmatched-request fallback and its route inventory once
no authority uses them. Which admission form the bound routes use until then is Q3.

`docs/guidance/repository/production-code.md` says the HTTP binding belongs to
whatever composes the process. This change amends that sentence: for the storefront's
routes the kit owns the binder and the composition mounts its output, which is still
the composition choosing what its process serves.

A note beside the decision, not work owed: holding the contracts as data in one
table keeps it possible to generate controllers from the contract descriptions
later, in the style of gRPC. That has not been a priority, and this change builds no
generator.

Rejected:

- Kit route services with a thin binding in each storefront. About 26 bindings would
  stay duplicated in two programs, each restating its contract, which is the
  duplication this change exists to remove.
- Kit router factories that take service accessors and the admission core, as the
  deal-servicing kit's does. Each factory would state its routes in code, the client
  would restate them, and `contract-driven-authenticated-routing` would rewrite the
  same routes again.

### D3 — The settlement routes are extracted with the rest, and settle status resolves its reference through the settlement kit

The settle, settle status, settle wait and refund routes are bound from the contract
table like every other shared route. The table takes in the declarations
`storefront_client.settlement_routes` holds today for settle, settle status and
refund, and each route dispatches to the domain's own settle hook: what a settlement
does is a domain's, a VM settlement job and an API-credit issuance being different
things.

The buyer's settle status resolves the reference it is given as the administrator's
settle wait does: by the settlement evidence whose reference it is, and otherwise by
the settlement evidence of the negotiation it names, through the settlement kit's
lookup. A storefront supplies its two lookups and nothing else. This closes the
roadmap's unowned gap on that route, which this change takes.

`move-settle-out-of-core` later retires these routes in favour of the lifecycle
routes. After this change it removes one binding and one set of contract rows, where
today it would remove a controller in each storefront.

Rejected: leaving the settle bindings in each storefront under a recorded exception
that names `move-settle-out-of-core`. That change is behind another that is not yet
designed, the two settle controllers are the least alike of the five pairs, and an
exception would keep the extraction rule unmet for the family where the copies have
drifted furthest.

### D4 — The storefront contracts carve-out is this change's first section

What the kits and the compute vocabulary packages import from `core/storefront` moves
to packages a kit may depend on, before any route service is added to the kit. After
it `kit/storefront`, `kit/capacity-publication`, `arkhai-vms` and `arkhai-bare-metal`
import nothing from the storefront role's composition, the four layer exception rows
are deleted, and this change owns those rows until then. `core/storefront` keeps the
role's persistence, migrations and identity authority.

The carve-out comes first because every route service, wire model and contract row
this change adds to the kit would otherwise be a new import of the role's
composition, and the package rules refuse a new dependency of the same shape while an
exception stands (`docs/guidance/repository/package-layers.md`, "Where the current
tree diverges"). It is a boundary change and is validated as one: the builds and
their contents, typing markers, the architecture check, the removal of every old
import, and every changed consumer's suites
(`docs/guidance/engineering/boundary-changes.md`).

Its shape is Q1: one contracts kit against one library kit, where each mechanism
moves, and what the domain registry's import of the resource-pool contracts means for
where the registry goes.

Rejected:

- A change of its own under the package and release readiness campaign, with this
  change extracting over the standing exception. This was the recommendation the
  owner declined (`interventions.jsonl`). It would add a design, reviews, a validation
  and a closeout for a move whose first consumer is this change, and extracting over
  the standing row adds the imports the rule refuses.
- Leaving it as the first step of the change it came from,
  `own-settlement-evidence-in-kit`, which held it and the four rows under its former
  name, `kit-owned-storefront-auth-and-persistence`. That change is about settlement
  evidence and shared tables, and the carve-out concerns neither.

### D5 — The compute storefront is extracted where it stands, and its move is the unification's

The VM storefront's package stays `market_storefront` under `domains/vms/storefront`
through this change, with its distribution, its commands and its image as they are.
The compute storefront's composition belongs under the compute family's directory,
`domains/compute`: a composition under a family directory composes that family's
domains, and API credits, which has no family, keeps a storefront of its own, so
there is no repository-wide storefront role for it to join
(`docs/guidance/repository/package-layers.md`, "Scope").
`unify-vm-and-bare-metal-storefronts` makes that move, renames the package, and
deletes the two scope exception rows, which it owns from now on. The guard test that
holds the VM storefront to declaring and not importing the bare-metal packages stays
until those rows go.

The move is the unification's because the rows' stated reason is that the VM
storefront installs the bare-metal domain and contribution, and only a storefront
that serves both domains from the family's directory removes that reason. A package
under the family directory is by rule one that composes both compute domains, which
is Goal 3's work and no extraction.

**Nothing gates executable assembly any longer.** Two questions were recorded as
gating it. Where the compute storefront lives is settled by this decision: assembly
is extracted in place. The Alkahest client seam is not this change's (D7). Nothing
therefore asks for the unification to land between this change's route set and its
assembly, and this change is not split.

Rejected:

- Moving and renaming the package here, with the extraction. The same 22,870 lines
  would be touched for two unrelated reasons in one change, and the result would be a
  package under the family directory that still serves one domain.
- `align-package-paths-with-layers` making the move after either change. It moves a
  package whose path says the wrong thing; this move changes what the package
  composes, which a path change alone does not decide.

### D6 — The executable stays the composition root

A kit composes nothing (`docs/guidance/repository/package-layers.md`, "Kind"). Each
storefront executable remains a composition root: it resolves its configuration,
builds and injects its frozen registry, builds its domain's contribution, and hands
the kit a composition. What moves into the kit is assembly the roots repeat around
the application: the seam through which services are built and reached, the loops'
creation, start and stop, the system status service, and the serving entry.

The root injects the registry, as "Storefront roots inject a frozen domain registry"
requires; the kit's assembly does not load one. Whether the API-credit storefront
registers a storefront contribution entry point is therefore its root's own detail
and not something the kit's assembly needs.

How services are reached, who owns the loops and what the status service reports are
Q6, Q7 and Q8.

Rejected: a composition root in the kit that loads the registry and assembles every
storefront. It would make a kit compose, and it would move the one thing a root must
decide, which domains its process serves, below the root.

### D7 — The Alkahest client seam is `move-escrow-into-alkahest`'s

This change designs no resource mechanism for settlement clients and adds no lifespan
step for them. Each contribution's service hook goes on building its chain probe from
the kit's policy and constructor, and `kit/storefront` keeps its dependency on the
Alkahest kit under the exception row `move-escrow-into-alkahest` owns, until that
change gives a mechanism's registration its typed resource model and moves the
constructor.

Two dead pieces in the area are removed here: the kit's eager factory
`build_alkahest_clients`, with its export and its tests (D9), and
`core/storefront/src/core_storefront/app_lifecycle.py`, with its test. Neither has a
production caller.

Rejected: landing the lifespan step here. The registration's resource model is that
change's to shape, and a step built before it would be a second resource mechanism.

### D8 — Paths, operations and models are unchanged; behaviour that differs between the copies converges

No shared route's path, signed operation, resource or wire model changes. Where the
two copies answer one request differently and nothing either domain's requirements
state calls for the difference, one behaviour is chosen for both and built once in
the route service (`docs/guidance/engineering/implementation.md`, "Composition from
one component"). Each such difference is listed with the behaviour chosen, the reason,
and the version bump of each package whose observable behaviour changes. A
difference a domain's requirements do call for stays, as a hook, with its reason
stated where the hook is declared.

The differences known today and a recommended behaviour for each are Q5; those of a
listing's close, pause and resume are decided in D13. The one route this change may
remove is Q10.

Rejected:

- Preserving each storefront's present answers behind per-domain switches. The drift
  would become configuration and outlive the extraction.
- Changing no observable behaviour at all. Two copies that already disagree cannot
  both be preserved by one route service.

### D9 — Work taken from other changes is built here

Five pieces of work came to this change when the changes that held them were
archived, split or rescoped, and each is built here. Their facts are in Context.

- **From `kit-owned-negotiation-runtime`.** The classification of a missing floor
  price moves into each domain's `evaluate_round` hook, so the kit reads no domain
  text, and the refusal string is kept. The VM and API-credit negotiation adapters
  import `stage_event` at module level, or record why one cannot. What carries the
  deleted `sync_negotiation` module's name is renamed, and the wheel test covers bare
  metal's storefront wheel.
- **From `kit-storefront-composition-seam`.** `run_negotiation_watchdog` goes, with
  the two policy fields only it reads, the API-credit storefront's setting of one of
  them, its export and the tests that drive it. `build_alkahest_clients` goes, with
  its export and tests; the policy and constructor stay (D7).
  `build_storefront_lifespan` imports `asynccontextmanager` at module level.
- **From `bare-metal-and-credits-domain-stacks`.** The API-credit storefront's listing
  service takes the contract its composition root builds, and the module getter has
  no caller below that root.
- **From `apicredits-end-to-end-lane`.** An integration test, through the lifespan
  and the canonical client, in which the API-credit storefront's own startup starts
  the loops, a lifecycle route holds them and steps one, and startup completes with
  the credits service unreachable. The quota authority is doubled at the HTTP
  boundary (`domains/apicredits/storefront/tests/site_authority.py`) and reaches the
  application through its composition seams, not by replacing a module's name. The
  storefront's loops stop at shutdown as Q7 settles, since that test would otherwise
  leave loop tasks running. How far "integration" reaches for the seven modules that
  assemble an application of their own is Q11.
- **From `own-settlement-evidence-in-kit`**, which held it under its former name,
  `kit-owned-storefront-auth-and-persistence`. The negotiations family's route
  service parses the negotiation list's buyer filter once, and the VM and API-credit
  storefronts' two copies are removed. The refusal's status stays 422; the detail
  for a pair that forms no identity is one of the differences Q5 settles. Bare
  metal's copy goes with its program (D1).

Rejected: a change for the leftovers. Each is small beside this change, and each is
in code this change rewrites or deletes.

### D10 — "The storefront shell" names `kit/storefront`

`docs/development/ARCHITECTURE.md` calls `kit/storefront` the shared storefront shell
that each domain's executable composes. This change's documents use the term for
that and for nothing else: not for the VM storefront, and not for the routes,
assembly and status service being extracted, which are named as what they are. The
executable is the composition root. The change keeps its name, which other changes
and the archive cite.

### D11 — Nothing here needs a real GPU or a real-host run

The change touches neither the Ansible layer nor how an adapter executes it. Its
system-level evidence is the VM lane and the API-credit lane, each completing its
deals on mock provisioning and the lane doubles through the composed storefronts. No
real-host run is owed, and no GPU is involved.

### D12 — No change gates this one

Everything this change builds on is on the development branch: the kit's application
and lifespan, the loop controller, the deal controls' route services, the settlement
route contract and the admission core. It waits for no open change.
`unify-vm-and-bare-metal-storefronts` is recorded as waiting on it. Six open changes
meet it at an edge each, none of them is needed first, and none waits for it:
`contract-driven-authenticated-routing` (D2), `move-settle-out-of-core` (D3),
`move-escrow-into-alkahest` (D7), `buyers-use-the-storefront-client`, whose callers
use the typed client whichever form its requests are built from (Q2),
`own-settlement-evidence-in-kit`, which starts from what the carve-out leaves in
`core/storefront` (Q1), and `compose-one-alkahest-fulfillment-step`, at the system
status service (Q8).

### D13 — One route service serves a listing's close, pause and resume, and the API-credit storefront takes the compute behaviour

The sequence around a listing's close, pause and resume is written once, in a
framework-free route service in `kit/capacity-publication`, the kit that owns the
close and the reopen, beside its administrator route service. Pause sets the flag.
Resume clears it, reopens a listing its seller closed, refuses one reconciliation
closed, and republishes an open one. Close closes as the seller. Bare metal's
`listing_controls.py` is its model. Each storefront supplies its listing's binding
and publication candidate as hooks, and the three routes are rows of the contract
table like every shared route (D2).

For the VM storefront nothing a caller sees changes. For the API-credit storefront
three answers change, and that is a behaviour change and no refactor:

| Request to the API-credit storefront | Answers today | Answers after |
|---|---|---|
| Resume a listing its seller closed | 200, "resumed and published"; the listing stays closed | 200; the listing is reopened locally and at every registry, and its closure reason is cleared |
| Resume a listing reconciliation closed | 200, "resumed and published"; the listing stays closed | 409 `listing_closed_by_reconciliation`, naming who closed it; the listing and its pause flag are unchanged |
| Close a listing while the database cannot be written | 500 | 503 `listing_close_incomplete`, the listing unchanged, for the seller to retry |

An exact retry of a close is `RECORDED` for every storefront. The API-credit
storefront declares it `RERUN` because a seller's close is terminal there; once a
resume can reopen one, a delayed retry that re-ran would close a listing its seller
had since reopened.

Each of the three is what `storefront-publication`'s "A seller's close is durable"
and "Registries converge on each listing's local status" ask of a storefront, so
those requirements are applied to the API-credit storefront and not changed.
`arkhai-apicredits-storefront` takes the version an incompatible change takes, a
minor one before 1.0.0, and the three answers are listed with the other converged
differences (D8, Q12).

The work came from `compose-one-alkahest-fulfillment-step` on 2026-12-11, which held
it under its former name, `kit-owned-listing-and-fulfillment-lifecycles`, and is now
the Alkahest fulfillment step alone. Two things are not part of it. Bare metal's
routes are not moved onto the route service: `unify-vm-and-bare-metal-storefronts`
deletes them (D1). The VM storefront's carry-over of a seller's close or pause onto
the listing that succeeds one written before shapes
(`domains/vms/storefront/src/market_storefront/services/listing_identity_carryover.py`)
stays in the VM contribution: it is one storefront's compatibility path.

Rejected:

- Binding the three routes over each domain's own listing service, as hooks. Two
  sequences that already disagree would stay, behind one binding, and the API-credit
  storefront would go on answering a resume of a closed listing with a success that
  did not happen.
- Keeping the API-credit storefront's answers behind a hook. Nothing in that
  domain's requirements asks for them, and the publication requirements ask for the
  other behaviour.
- Moving bare metal's module into the kit as the route service and composing bare
  metal onto it first. Its sequence is the model; its routes belong to a program
  that is going.

## Open Questions

Each is decided in this change's design session.

### Q1 — The carve-out's shape

What the kits import from `core/storefront` is of three kinds: data shapes and
protocols (`PublicationSource`, `CapacityDelta`, the capacity protocols, the wire
models), mechanisms a kit constructs or runs (`AggregateCapacityClient`, the
publication runner, registry publication, the projection cache), and assembly
(`build_storefront_app`, its OpenAPI helper, the background-task starter, the domain
registry and contribution discovery, the admission constants). A contracts package
may depend only on core, the identity, capability-shape and capability-admissibility
kits, and its family's vocabulary (`docs/development/ARCHITECTURE.toml`,
`kind_allowlists.contracts`), and the domain registry imports
`market_resource_pools_contracts`.

- (a) **One contracts kit, and each mechanism moves to the kit that uses it.**

  | From `core/storefront` | To |
  |---|---|
  | `models/`, `publication_sources.py`, `capacity.py`'s shapes and protocols, the placement protocol, `SellerClosedListingError`, the role names | a storefront contracts kit |
  | `aggregation.py`'s client, `site_projections.py`, `publication_runner.py`, `registry_publication.py` | `kit/capacity-publication` |
  | `app_composition.py`, `openapi.py`, `app_startup.py`, `domain_registry.py`, `domain_plugins.py`, the rest of `admission.py` | `kit/storefront` |

  The registry lands in a library kit, so its import of the resource-pool contracts
  breaks no allowlist. `kit/storefront` gains FastAPI as a declared runtime dependency,
  which today it reaches through the packages it imports.
- (b) **One library kit holding all of it.** One move and one import rewrite. A
  client, which may depend on contracts and not on a library kit, could then not read
  the wire models or the contract table from it (Q2), and the kit would be a second
  storefront role package under another name.
- (c) **One contracts kit that also holds the registry**, with the contracts
  allowlist widened to admit the resource-pool contracts. The registry is a mechanism
  with validation and digests, not a data shape, and the allowlist would be widened
  for every contracts package to place it.

Recommended: (a). It puts each thing where its layer and kind already say it
belongs, and it is the only one that leaves the typed client able to read the wire
models and the contract table. It would move to (b) if the session finds the
mechanisms too entangled with the persistence client to move apart from it.

The session also settles the version each of the roughly ten distributions takes.
What remains of `core/storefront` is not settled here:
`own-settlement-evidence-in-kit` asks whether the shared persistence client leaves
the role package, and `align-package-paths-with-layers` moves what is
left to the path its layer gives it.

### Q2 — Where the contract table and the wire models live

The typed client must build its requests from the table (D2). A client package may
depend on contracts packages, core and the identity kit, and on nothing else
internal.

- (a) **In the storefront contracts kit of Q1.** The table, the wire models and
  `ExactRetry`, which the identity kit defines, are all within what a contracts
  package may hold. `storefront_client.settlement_routes` moves there as rows of the
  one table. The client and `kit/storefront`'s binder both depend on it.

  ```text
  storefront contracts kit:  ROUTES = (
      Route("POST", "/api/v1/negotiate/new", "negotiate_new", roles=("buyer",),
            resource=body("listing_id"), exact_retry=RECORDED,
            request=NegotiateNewRequest, response=NegotiateNewResponse),
      Route("POST", "/api/v1/listings/{listing_id}/close", "close_listing", ...),
      ...)
  client:           builds each request from its row
  kit/storefront:   binder(ROUTES, services) -> router
  ```

- (b) **In the client package**, beside the settlement routes, as today. The binder
  would then depend on the client package, and the wire models would have to move
  there too or be named by import path.
- (c) **In `kit/storefront`.** The client could not depend on it.

Recommended: (a). It follows the deal lifecycle routes, whose table lives in a
contracts kit that the client and the router both read.

The session also settles the table's one row type, since five exist today (Context,
"How a route's contract is declared"), and whether a kit that owns a route service
of its own, such as the pool-override kit, restates its contract as rows of that
type or is bound from the declaration it has.

### Q3 — Which admission form the bound routes use

The admission core's middleware form takes one table for the whole application and
refuses a route that also admits through a dependency. A storefront's application
also mounts the deal-servicing kit's lifecycle router, which admits through
dependencies and stays with `contract-driven-authenticated-routing` (D2).

- (a) **Table-declared, admitted through the request-dependency form.** The binder
  gives each route it builds a `ContractAdmission` that binds from the route's row.
  The application stays in the form it is in, the deal-servicing router mounts
  unchanged, and the fallback and the inventory go on covering it.
  `contract-driven-authenticated-routing` later switches the storefronts to the
  middleware form by handing `install` the table that already exists.
- (b) **The middleware form now.** The storefront's table implements `RouteTable`,
  and the deal lifecycle routes are declared in it from their own contracts table,
  with the deal-servicing router's dependencies removed for the storefronts. This
  takes deal-servicing's share too, which the owner left with the other change.
- (c) **The admission core learns to admit an application in both forms.** A change
  to the core for a state that is meant to be temporary.

Recommended: (a). Every storefront route is declared in a table, which is the share
this change took, and no other package's routes are rewritten to get there. It would
move to (b) if `contract-driven-authenticated-routing` is designed first and moves
deal-servicing's router itself.

### Q4 — A contribution's own routes

Twenty-five of the VM storefront's routes and one of the API-credit storefront's are
on paths the other does not serve (Context, the route table). Twelve of the VM
storefront's are administrator routes, most of them binding a kit's route service
for capacity or pool overrides or core's identity authority.

- (a) **A contribution supplies contract rows and handlers for its own routes, and
  the same binder builds them.** Every route of a storefront is then in a table: the
  kit's for the shared ones, the contribution's for its own. The composition gives
  the binder both.

  ```text
  kit table:            negotiate_new, close_listing, settle_escrow, admin_system_status, ...
  VM contribution:      create_listing, claim_listing, admin_identity_rotations, vm_heartbeat, ...
  API-credit contribution:  publish_from_quota
  composition:          binder(kit table + contribution table, services) -> router
  ```

- (b) **A contribution keeps routers of its own**, declared inline as today and
  passed to the composition beside the binder's router. The shared routes alone are
  in a table, and each storefront keeps two declaration forms.
- (c) **(a) for the API-credit storefront and for the VM routes that bind a kit route
  service; (b) for the rest of the VM storefront's until the unification**, which
  reworks those controllers to dispatch by a record's registration.

Under (a) a table assembled from the kit's rows and a contribution's is held to what
the provisioning service's table of contributions is held to
(`docs/guidance/repository/production-code.md`, "Route contracts and their HTTP
binding"): every mounted route resolves to exactly one row and every row to a mounted
route, two rows of different owners that one method and path could both match are
refused when the table is composed, and a row's path pattern keeps to the restricted
grammar that makes that overlap decidable.

Recommended: (a). The share taken from `contract-driven-authenticated-routing` is
every storefront route, and under (b) or (c) that change would still have storefront
routes to move. It would move to (c) if the session finds the VM storefront's own
routes are most of what the unification rewrites.

Under each, a route that binds a kit's route service takes its contract row from the
kit that owns the service, as the pool-override routes do today.

One of the VM storefront's own routes has a second claim on where its contract
lives. The heartbeat has no typed client, and `buyers-use-the-storefront-client`
gives it one, recommending the domain package both a buyer and a storefront install.
A route's client is written against its contract, so under (a) the heartbeat's row
and wire models sit where that client can import them, and not in the storefront's
package. Whichever of the two changes lands second writes its half against the
other's.

### Q5 — What each difference between the copies converges on

D8 has each difference chosen once. Those known today, with a recommendation each:

| Difference | VM storefront | API-credit storefront | Recommended |
|---|---|---|---|
| An invalid proposal amount | 400, `invalid_proposal_amount` | not mapped | The VM storefront's: a typed refusal the buyer can act on |
| A negotiation list filtered by a buyer pair that forms no identity | 422 with the error's own text, from a handler that also covers the list read | 422 `invalid buyer principal`, from a handler around the identity alone | The API-credit storefront's: a fixed detail, and a handler that cannot turn a failed list read into 422 |
| An accept under a settlement selection other than the pinned one | not checked in the controller | 409 | The API-credit storefront's, in the route service, unless the negotiation runtime already refuses it for both, in which case the controller check goes |
| A response that fails its own model | escapes to the framework | logged, then 500 with the error text | The API-credit storefront's: the failure is logged where the storefront's logs are read |
| System status roles | administrator and service | administrator | Administrator and service: the provisioning service reads the compute storefront's status as a service peer (`provisioning/compute/service/src/compute_provisioning_service/services/system_status.py`), and the API-credit storefront trusts no service peer, so the role admits no one there |
| System status model | `VmSystemStatusResponse` | `HealthResponse` | Q8 |

A listing's close, pause and resume are not in the table: D13 decides them. The rest
of the listing controllers, the negotiation and settlement controllers,
`admission.py`, `lifecycle_steps.py` and `startup.py` are counted and not yet
compared line by line. The session's first work is that comparison, on the pattern
of the table above, and each row it adds is decided there.

One difference is a wire model's and so is not converged here (D8). The Alkahest
settle's request differs by domain: the VM storefront's `VmSettleRequest` refuses a
restated chain as an unknown member, and the API-credit storefront's
`ApiCreditsSettleRequest` names `chain_name`, which its Alkahest stage requires, and
`settlement_mechanism`. The settle route's row carries each domain's request model
as it stands, supplied with the domain's settle hook (D3).
`buyers-use-the-storefront-client` proposes removing the difference; if it does, the
row has one model.

### Q6 — How a route service reaches a storefront's services

A route service the kit owns cannot read a storefront's module-level variables
(`docs/guidance/repository/production-code.md`, "Route contracts and their HTTP
binding"). The kit's lifespan already holds whatever a composition's `build` hook
returns.

- (a) **The binder takes accessors over what the lifespan holds, and a storefront's
  own code keeps its module-level variables.** Each family's route service is built
  from a typed set of collaborators the composition's `build` hook returns, as the
  deal-servicing router takes a callable returning its services. The 124 and 74
  module-level references stay where a domain's own services read them.
- (b) **Every module-level service becomes an instance here**, and `container.py`
  goes from both storefronts. The whole of each storefront's service layer is
  rewritten in a change that is about its routes and assembly.
- (c) **The kit's route services read the storefront's module through an accessor
  the root supplies.** The module state stays the source, and the kit reaches it by
  one more indirection.

Recommended: (a). It removes module state from every shared route without making
this change rewrite both service layers. `unify-vm-and-bare-metal-storefronts` needs
a service set per registration (its Q3), which (a) gives a seam for and (c) does not.

### Q7 — Who creates, starts and stops the loops

Three arrangements exist (Context, "What each root assembles" and "Shutdown").

- (a) **The kit's lifespan owns the controller.** It creates one per application,
  hands it to the composition's hooks to register their loops and steps, starts the
  loops after the `start` hook, and awaits `stop_loops()` before the `stop` hook
  drops any service. A contribution registers what it runs and supplies its timings.

  ```text
  lifespan:  build -> controller -> start hook (registers loops) -> start_loops
             ... serving ...
             await stop_loops -> stop hook -> container released
  ```

- (b) **Each root keeps creating and starting its controller, and the kit's lifespan
  only stops it**, through a controller the composition names.
- (c) **The kit runtimes register their own loops**, and a domain supplies timings
  alone. The negotiation, settlement and capacity kits would then each know the
  storefront kit's controller.

Recommended: (a). One place creates, starts and stops, every storefront's loops are
awaited before its services go, and the VM storefront's module-level controller,
which outlives its application, goes. This is also what stops the API-credit
storefront's loops for the startup test of D9. It would move to (b) if a controller
created by the lifespan cannot be reached by the VM storefront's lifecycle module
without the rewrite Q6 (b) describes.

### Q8 — One system status service

Both storefronts report through a `SystemService` of their own (440 and 119 lines)
and bind the same four routes. The API-credit storefront answers core's
`HealthResponse`; the VM storefront answers a subclass of it.

- (a) **One kit status service that assembles named sections.** The kit reports what
  it owns: the registry's registrations, the trading pause, each loop's state and
  last outcome, the time source, the readiness checks. A contribution's hook returns
  its own sections, such as site projections and publication derivation for the
  compute storefront. The response model is `HealthResponse`, whose fields are
  already optional by section.

  ```text
  GET /api/v1/system/status
  { "status": "ok", "paused": false, "storefront_domains": [...],
    "lifecycle": { "publication": {...}, ... }, "time": {...},      <- kit
    "site_projections": {...}, "publication_derivation": {...} }    <- contribution
  ```

- (b) **Each domain keeps its status service behind one binding.** The route is
  shared and what it reports is assembled twice.

Recommended: (a), with the VM storefront's subclass folded into the sections it
adds, so that no field of the released response is renamed or dropped.

One section has a second writer. Bare metal's status reports, as
`settlement_manual_required`, the settlement journal's count of obligations parked
for an operator, and `compose-one-alkahest-fulfillment-step` has every storefront
report it.
Whichever of the two changes lands second puts the count in the form the other left:
as a section the settlement kit contributes, if this one is first.

### Q9 — The operator command line

Each storefront has a command line of its own: `market-storefront` with groups for
configuration, contact, deals, escrow, network, pool overrides and settlement and
commands for logs and publication, and the API-credit storefront's with `serve`,
`publish`, `listings` and `check-payments`. Each ends in a `run_serve` that starts
the application.

- (a) **Not this change's.** The serving entry and the migration entry are assembly
  and move with it (D6). Every other command stays in its domain's package.
- (b) **A kit command line with groups a contribution registers**, as the buyer
  executable loads its domains.

Recommended: (a). Two command lines whose commands are mostly one domain's own would
share a framework and little else. One command line for the two compute domains is
the unification's (its Q8), which is released to decide it without waiting for a
kit framework.

### Q10 — The VM storefront's projection refresh route

`POST /api/v1/admin/capacity/projections/refresh` is served by the VM storefront
alone. The `site-projections` loop's run-cycle step does exactly the poller's cycle
over the shared projection state, so a step observes every change a forced refresh
would. The route and `admin_refresh_site_projections` on the canonical client are in
`marketplace-v0.4.0`. Its callers in the tree are one end-to-end helper
(`e2e-tests/tests/e2e/roles/scenarios/vms/host_registry.py`) and the VM storefront's
integration test of the projection state.

- (a) **Retire it here.** The route, the client method and their tests go, the
  callers move to the step, and the storefront and the client each take an
  incompatible version bump. It is the one wire removal this change makes (D8).
- (b) **Keep it as one of the VM contribution's own routes** (Q4), declared in its
  table.
- (c) **Leave it and record it as an unowned gap.**

Recommended: (a). The route duplicates a control every storefront already has, the
question has no other owner, and the removal is small. It is not needed for the
extraction: the route is not shared, so (b) costs this change nothing either.

### Q11 — How far "integration" reaches for the API-credit storefront's tests

Seven integration modules assemble a `FastAPI()` of their own from the storefront's
production routers and its admission core (Context). The routers they assemble are
replaced by the binder's router in this change, so each is edited here in any case.

- (a) **The narrow reading.** The startup proof of D9 is required. The seven are
  re-pointed at the router the binder builds, with the least change, and stay
  application-assembling tests.
- (b) **The broad reading, once.** Each of the seven is rebuilt on the production
  application through its lifespan and the canonical client, in the section that
  moves assembly into the kit, so that each is rewritten one time.
- (c) **The broad reading, first.** The seven are rebuilt on today's production
  application before anything moves. They would be rebuilt again when startup moves.

Recommended: (a). The startup proof is what was missing; what the seven prove about
routes and admission is not weakened by assembling the binder's router directly, and
(b) enlarges the assembly section by seven test modules for no behaviour it changes.
It would move to (b) if the session finds the seven cheaper to rebuild than to
re-point.

### Q12 — What is owed to marketplace 0.4.0

`marketplace-v0.4.0` carries every distribution this change edits and the
`storefront` image (Context, "Released"). This change alters no table, no migration
chain, no configuration key and no chart, so no state a deployment holds needs a
path. What changes for a deployment upgrading from that release is of three kinds:

- Python import paths of what the carve-out moves, for the distributions' own
  consumers;
- the refusals D8 converges, and the buyer's settle status resolving a reference in
  one more way (D3);
- the API-credit storefront's three answers on a listing's resume and close (D13),
  which that release carries in their present form;
- the projection refresh route and its client method, if Q10 retires them.

- (a) **Version bumps and no compatibility path.** Before 1.0.0 no interface owes
  backward compatibility: an incompatible interface takes its minor bump, and state
  alone owes roll-forward migration
  (`docs/guidance/repository/package-versions.md`, "Before 1.0.0"). Old imports are
  removed in the change that moves them.
- (b) **Re-exports from `core/storefront` for one release**, and the refresh route
  kept for one release, each with a row in the release handbook's list of
  compatibility to retire.

Recommended: (a). Every consumer of the moved modules is in this repository and
upgrades with it, storefronts and their clients are released and upgraded together,
and a re-export from the role's composition would keep the very edge the carve-out
removes.

### Q13 — The order of this change's sections

- (a) **Contracts, routes, assembly, leftovers.** First the carve-out (D4). Then the
  contract table, route services and binder, one family at a time, each family's
  controllers deleted from both storefronts as it lands: system, negotiate,
  negotiations, listings, settlement. Then the loops, shutdown, the status service
  and the serving entry, with the API-credit startup test. The small taken work goes
  with the section that touches its file.
- (b) **Contracts, assembly, routes.** Assembly first gives the route services the
  lifespan's seam before they exist, at the cost of binding the old controllers to it
  for a section.
- (c) **Routes first, over the standing exception, and the carve-out last.** Refused
  by D4.

Recommended: (a). The route services need only what the lifespan already holds (Q6
(a)), so nothing in assembly has to precede them, and the families can land in the
order of least drift first.

### Q14 — Provisional answers

Each follows from something settled or from the nearest precedent, and is confirmed
or moved in the design session.

- **Requirements this change modifies**, their deltas written once Q1 to Q8 settle.
  `market-composition`: "Role-owned executable composition", which calls the
  storefront executables domain-owned composition roots and is restated for what a
  root still does (D6); "Cross-cutting storefront runtime is kit-owned", whose
  scenario "A new domain composes a storefront" still speaks of middleware;
  "Storefront timer loops are held and stepped through one kit controller", for who
  creates and stops the controller (Q7); "An extracted concern leaves no domain-local
  implementation", restated over the storefronts that remain (D1); "Storefront deal
  controls are kit-owned route services", "The trading pause is one process-local kit
  mechanism" and "Storefront time is configured and set through one kit route
  service", each of which has every storefront bind the service behind its own
  authentication. `settlement-servicing`: "The settle wait resolves a settlement by
  its reference or its negotiation", extended to the buyer's status (D3). One
  requirement is added for the contract table and the binder (D2).
- **Requirements applied and not changed.** `storefront-publication`'s "A seller's
  close is durable" and "Registries converge on each listing's local status" already
  ask of every storefront what D13 gives the API-credit storefront. The listing
  controls' route service is added to `market-composition` beside "Storefront deal
  controls are kit-owned route services", and `openspec/specs/api-credits/spec.md`
  gains a scenario for a seller's reopen if the session finds that capability should
  state it.
- **Stale permanent text corrected on the way.**
  `openspec/specs/market-composition/architecture.md`, "Storefront composition kit",
  describes an ordered route and middleware contribution; a composition carries
  routers and an admission core.
- **Test levels.** A route service is unit-tested with fakes of its collaborators.
  The binder is library-integration-tested against the rules of Q4: every row of a
  table is mounted once, every mounted route resolves to one row, and a table with
  two rows one request could match is refused. Each storefront has application
  integration tests through its lifespan and the canonical client for one route of
  each family, and a conformance test that its composition mounts every row of the
  kit's table. The
  typed client is tested against the table, not against literals. The VM and
  API-credit lanes are the system-level proof and repeat none of these.
- **Terms.** "Route contract table" and "binder" are new to a reader of the
  storefront's documents. Each is defined in
  `docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities", with this
  change.
- **The API-credit storefront's registry.** It goes on building a one-registration
  registry in its root (D6).
- **The time source.** Each root installs it before anything reads the time, as
  `openspec/specs/market-composition/configuration.md`, "The storefront's time
  source", says; the serving entry the kit gains does not install it.
- **Documents.** `docs/development/ARCHITECTURE.md`, "Composition from above and
  below", "Kit areas" and "Capacity publication and multi-domain storefront
  composition"; `openspec/specs/market-composition/architecture.md`, "Package
  ownership", "Frozen storefront registry and executable ownership" and "Storefront
  composition kit"; `docs/guidance/repository/production-code.md`, "Route contracts
  and their HTTP binding"; `openspec/specs/market-composition/testing.md`;
  `docs/development/ROADMAP.md`, Goal 4.

### Q15 — Implementation cadence

Recommended: four rounds, under the order of Q13 (a). First, the carve-out, with the
architecture check passing and the four rows deleted; two sessions, since the import
rewrite reaches about 150 files and ten distributions. Second, the contract table,
the binder, and the system, negotiate and negotiations families, with the typed
client reading the table; two sessions. Third, the listing family with the listing
controls' route service (D13), the settlement family, the convergence of Q5 and a
contribution's own routes (Q4); two sessions. Fourth,
the loops, shutdown, the status service, the serving entry, the API-credit startup
test and what remains of the taken work; two sessions. Another answer to Q13 changes
the order of the rounds, not their content.

## Verification

Provisional levels are in Q14. The acceptance is that the VM lane and the API-credit
lane each complete their deals through storefronts that hold no controller for a
shared route, no loop start or stop of their own and no status service of their own;
that `make check-architecture` passes with the four layer exception rows gone; that
the API-credit storefront's whole startup runs under a test; and that an application
integration test of the API-credit storefront reopens a listing its seller closed,
is refused a resume of one reconciliation closed, and is answered a retryable
refusal for a close its database cannot record. Nothing here is
proven on a real host (D11), and bare metal's program is proven only to keep running
(D1).

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 the change covers the two storefronts that remain | `openspec/specs/market-composition/spec.md`, "An extracted concern leaves no domain-local implementation"; `docs/development/ROADMAP.md`, Goal 4 |
| D2 one route contract table, kit route services and one binder | `openspec/specs/market-composition/spec.md` and `openspec/specs/market-composition/architecture.md`, "Storefront composition kit"; `docs/guidance/repository/production-code.md`, "Route contracts and their HTTP binding"; `openspec/specs/marketplace-identity/architecture.md`, "The admission core"; `docs/development/ARCHITECTURE.md`, "Kit areas" |
| D3 the settlement routes are extracted, and settle status resolves through the settlement kit | `openspec/specs/settlement-servicing/spec.md`, "The settle wait resolves a settlement by its reference or its negotiation"; `docs/development/ROADMAP.md`, Goal 4 |
| D4 the storefront contracts carve-out is this change's first section | `docs/development/ARCHITECTURE.md`, "Repository layers" and "Kit areas"; `openspec/specs/market-composition/architecture.md`, "Package ownership" and "Storefront composition kit"; `docs/development/ARCHITECTURE.toml` |
| D5 the compute storefront is extracted where it stands | None: the change index and `docs/development/ARCHITECTURE.toml`'s owner fields record which change owns the move |
| D6 the executable stays the composition root | `openspec/specs/market-composition/spec.md`, "Role-owned executable composition" and "Cross-cutting storefront runtime is kit-owned"; `openspec/specs/market-composition/architecture.md`, "Frozen storefront registry and executable ownership"; `docs/development/ARCHITECTURE.md`, "Composition from above and below" |
| D7 the Alkahest client seam is `move-escrow-into-alkahest`'s | None: `docs/development/ARCHITECTURE.toml` names the exception's owner |
| D8 paths, operations and models are unchanged; differing behaviour converges | The specification that owns each converged behaviour, named with Q5 |
| D9 work taken from other changes is built here | `openspec/specs/market-composition/testing.md`, for the API-credit storefront's startup proof |
| D10 "the storefront shell" names `kit/storefront` | None: `docs/development/ARCHITECTURE.md` already uses the term so |
| D11 no real GPU or real-host run | None: stated under "Verification" |
| D12 no change gates this one | None: the change index's "Depends on" records it |
| D13 one route service serves a listing's close, pause and resume | `openspec/specs/market-composition/spec.md`, beside "Storefront deal controls are kit-owned route services"; `openspec/specs/storefront-publication/architecture.md`, "Durable seller close"; `openspec/specs/api-credits/spec.md`, if the design session adds the scenario |
