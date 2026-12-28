# Move the storefront's routes, assembly and status service into the kit

> **Owed before this design is settled: reverification against
> [`establish-shared-sdk-contract`](../establish-shared-sdk-contract/design.md)**,
> which on 2026-12-28 took part of this change. Each storefront's routes are declared in that
> storefront's own OpenAPI specification and built from it, and its client is generated
> from it. So there is no shared route contract table and no binder (design D2), and where the
> table lives, which admission form routes use and how a contribution declares its own
> routes (Q2, Q3, Q4) are answered. This change keeps the kit's route services, the contracts
> carve-out (D4, Q1), the convergence of behaviour (D8, D13, Q5), assembly and the status
> service. `contract-driven-authenticated-routing`, which the text below names, was absorbed
> by that change and is removed.

## Why

Goal 4 is a market domain that is a composition of kit: codecs, a contract and
configuration. The negotiation, settlement, capacity, publication and timer-loop
runtimes are kit-owned, and `kit/storefront` builds every storefront's application,
runs its lifespan and installs its admission core. Beneath them, the two storefronts
that remain each carry a copy of the same program.

- **The same routes are bound twice.** The API-credit storefront serves 27 routes, and
  26 of them are on paths the VM storefront also serves. Nineteen of the 26 are the
  listing, negotiation, settlement and system routes, which each storefront binds in
  controller modules of its own over the same core models: five modules of 1,434
  lines in the VM storefront and five of 954 in the API-credit storefront. The other
  seven bind kit route services, once per storefront.
- **The copies already answer differently.** The VM storefront refuses an invalid
  proposal amount with 400 `invalid_proposal_amount` and the API-credit storefront
  does not map that error; the API-credit storefront refuses an accept whose
  settlement selection differs from the pinned one and the VM storefront's controller
  does not check; the system status route admits the service role in one and not the
  other; each resolves the buyer's settle status reference its own way; and the
  API-credit storefront answers a resume of a closed listing with a success while the
  listing stays closed, where the VM storefront reopens a seller's close and refuses
  a reconciliation close.
- **A route's contract is stated by the client and again by each storefront, each in
  a form of its own.** The typed client states each operation and resource as
  literals. The VM storefront declares them inline per route, the API-credit
  storefront in an operation table, bare metal's in a route table. Only the three
  settlement routes have one declaration that the client and the storefronts both
  bind from.
- **Each storefront assembles itself around the kit's application.** Each root builds
  its own services into module-level variables, creates, starts and stops its loop
  controller its own way, and carries its own system status service. The API-credit
  storefront cancels its loops at shutdown without waiting for them, the VM storefront
  leaves them running, and no test runs the API-credit storefront's whole startup.
- **The kits that would hold shared routes depend upward.** `core/storefront` is the
  storefront role's composition, and `kit/storefront`, `kit/capacity-publication` and
  both compute vocabulary packages import it under four recorded exceptions to the
  layer rule. Every route service added to the kit would deepen an edge the rules say
  must not grow.

`unify-vm-and-bare-metal-storefronts` is recorded as waiting on this change.

## What Changes

- **The storefront's contracts leave the role composition first.** The hook shapes,
  wire models, registry and assembly helpers the kits import from `core/storefront`
  move to where a kit may depend on them, and the four layer exceptions go (design
  D4). Their shape is the design's Q1.
- **Every route the two storefronts share is declared once and bound once.** The kit
  owns one route contract table and the route services behind it, and one binder
  builds the router a composition mounts from that table. The typed client builds its
  requests from the same table (D2). This is the storefronts' share of
  `contract-driven-authenticated-routing`, which keeps the registry and
  deal-servicing.
- **The settlement routes are extracted with the rest**, dispatching to each domain's
  own settle hook, and the buyer's settle status resolves its reference through the
  settlement kit, as the administrator's settle wait does (D3).
- **Assembly outside the application moves into the kit**: service construction
  behind one seam, the loops' creation, start and stop, and one system status service
  (D6; Q6, Q7 and Q8). The executable stays the composition root and injects its
  registry.
- **Behaviour that differs between the two copies converges on one**, each difference
  listed with the behaviour chosen (D8, Q5).
- **Bare metal's storefront program is not composed onto any of it.**
  `unify-vm-and-bare-metal-storefronts` deletes that program; here it is touched only
  where a kit signature changes under it (D1).
- **The compute storefront is extracted where it stands**, under `domains/vms`. Moving
  it to the compute family's directory and renaming its package is
  `unify-vm-and-bare-metal-storefronts`'s, with the two scope exceptions recorded
  against that move (D5).
- **Small work taken from five other changes is built here** (D9):
  - from `kit-owned-negotiation-runtime` (archived 2026-12-11): the kit negotiation
    runtime stops classifying a missing floor price by a domain's error message; the
    VM and API-credit negotiation adapters import `stage_event` at module level; and
    what still carries the deleted `sync_negotiation` module's name is renamed, with
    the wheel test extended to bare metal's storefront wheel;
  - from `kit-storefront-composition-seam` (archived 2026-12-11): the kit's unused
    watchdog loop and its unused eager chain factory are removed, and
    `build_storefront_lifespan`'s function-level import moves to module level;
  - from `bare-metal-and-credits-domain-stacks` (archived 2026-12-11): the API-credit
    storefront's listing service takes the contract its composition root builds, and
    the module getter has no caller below that root;
  - from `apicredits-end-to-end-lane`, split on 2026-12-11 (the rest is
    `hold-the-api-credit-lane-timers`): an integration test of the API-credit
    storefront's whole startup, its loops stopped at shutdown, and the reading of
    "integration" for seven of its modules that assemble an application of their own,
    which is the design's Q11;
  - from `own-settlement-evidence-in-kit`, under its former name
    `kit-owned-storefront-auth-and-persistence`: the administrator's negotiation list
    parses its buyer filter once, in the route service, and the VM and API-credit
    storefronts' two copies are removed.
- **One route service serves a listing's close, pause and resume**, over the kit's
  close and reopen, and the API-credit storefront takes the compute storefront's
  behaviour on those routes (D13). That is a behaviour change for the API-credit
  storefront: a resume reopens a listing its seller closed and is refused with 409
  for one reconciliation closed, where today either is answered as resumed and stays
  closed; and a close its database cannot record answers a retryable 503, where
  today it answers 500. The work came from `compose-one-alkahest-fulfillment-step`.

What the storefront contracts' package is, where the contract table lives, which
admission form the bound routes use, how a contribution's own routes are declared,
which behaviour each difference converges on, and the order of this change's sections
are open in the design's "Open Questions".

## Capabilities

### Modified Capabilities

- `market-composition`: the route contract table, route services and binder are
  kit-owned; a storefront executable is a composition root that injects its registry
  and contributes hooks; the loops are created, started and stopped by the kit's
  lifespan.
- `settlement-servicing`: the buyer's settle status resolves a reference as the
  settle wait does.
- `storefront-publication` is applied and not modified: "A seller's close is durable"
  and "Registries converge on each listing's local status" already ask of every
  storefront what the API-credit storefront takes (D13).

`.openspec.yaml` sets `skip_specs` until the design session settles the open
questions. The requirements a design would modify, by title:

- `market-composition`: "Role-owned executable composition", "Cross-cutting
  storefront runtime is kit-owned", "Storefront timer loops are held and stepped
  through one kit controller", "An extracted concern leaves no domain-local
  implementation", "Storefront deal controls are kit-owned route services", "The
  trading pause is one process-local kit mechanism" and "Storefront time is
  configured and set through one kit route service".
- `settlement-servicing`: "The settle wait resolves a settlement by its reference or
  its negotiation".

One requirement is added to `market-composition` for the route contract table and the
binder, and one for the listing controls' route service.

### New Capabilities

None.

## Non-Goals

- Composing bare metal's storefront program onto the kit's routes, or moving any of
  it. `unify-vm-and-bare-metal-storefronts` deletes it (D1).
- Making one storefront serve two domains, moving the compute storefront to the
  compute family's directory, or renaming its package, distribution or command (D5).
- The Alkahest fulfillment step, which is `compose-one-alkahest-fulfillment-step`'s,
  and the settlement evidence store and the rule for shared tables, which are
  `own-settlement-evidence-in-kit`'s.
- The VM storefront's carry-over of a seller's close or pause onto the listing that
  succeeds one written before shapes. It stays in the VM contribution (D13).
- The registry's and deal-servicing's routes, and retiring the admission core's
  request-dependency form, which stay with `contract-driven-authenticated-routing`.
- A generator of controllers or clients from the contract table (D2).
- A resource mechanism for settlement clients. The Alkahest client seam is
  `move-escrow-into-alkahest`'s (D7).
- Any change to a route's path, signed operation or wire model, beyond the one
  retirement the design's Q10 puts to the session (D8).
- Evidence from a real host or a GPU (D11).

## New paths

The paths this change creates, each marked possible where its design decides whether it does:

- `kit/storefront-contracts` (possible)

## Dependencies and Related Changes

- **No dependency** (D12).
- **`unify-vm-and-bare-metal-storefronts` waits on this change** by its own recorded
  default, and takes from it the compute storefront's move to the compute family's
  directory, the package's rename and the two scope exceptions (D5).
- **Took the storefronts' share of `contract-driven-authenticated-routing`** (D2):
  declaring every authenticated route of the storefronts that remain in a route
  contract table. That change keeps the registry, deal-servicing and the retirement
  of the request-dependency form.
- **Took the storefront contracts carve-out and its four layer exceptions from
  `own-settlement-evidence-in-kit`** (D4), which held them under its former name,
  `kit-owned-storefront-auth-and-persistence`. That change is now the settlement
  evidence store and the rule for shared tables, and does not wait for this one.
- **Took the route service for a listing's close, pause and resume from
  `compose-one-alkahest-fulfillment-step`** (D13), which held it under its former
  name, `kit-owned-listing-and-fulfillment-lifecycles`.
- **Took the roadmap's unowned gap** on the buyer-facing settle status route resolving
  its reference its own way (D3).
- **`move-settle-out-of-core`** later retires the settle, settle status and refund
  routes in favour of the lifecycle routes. After this change it retires one binding
  and one set of contract rows (D3).
- **`move-escrow-into-alkahest`** owns the exception for `kit/storefront`'s
  dependency on the Alkahest kit and lands the registration's resource model; this
  change builds nothing in its place (D7).
- **Took small work from** `kit-owned-negotiation-runtime`,
  `kit-storefront-composition-seam` and `bare-metal-and-credits-domain-stacks`, all
  archived 2026-12-11, and the API-credit storefront's half of
  `apicredits-end-to-end-lane` when it was split on 2026-12-11, and the negotiation
  list's buyer-filter parsing from `own-settlement-evidence-in-kit` on 2026-12-11;
  "What Changes" lists each (D9). `hold-the-api-credit-lane-timers` neither waits for
  this change nor is waited for.
- **`compose-one-alkahest-fulfillment-step`** adds no route and neither waits for this
  change nor is waited for. Both changes touch what the system status reports
  (design Q8).
- **`buyers-use-the-storefront-client`** has production buyers call the typed client,
  which after this change builds every shared request from the contract table.
  Either order works, and whichever lands second reverifies against the other.
- **`align-package-paths-with-layers`** moves `core/storefront` to the path its layer
  gives it, after the carve-out leaves it a role composition alone.
- **Builds on**, all archived: `kit-storefront-composition-seam` (the kit's
  application and lifespan, and the extraction rule),
  `kit-owned-storefront-loop-lifecycle` (the loop controller and its routes),
  `bare-metal-mock-provisioned-deal` (the deal controls as kit route services),
  `settle-through-arkhai-payments` (the settlement route contract),
  `redesign-authenticated-requests` (the admission core) and
  `unify-introduction-custody` (the introduction route service and its clients).

## Impact

`core/storefront`, `kit/storefront`, `kit/capacity-publication`, the storefront
contracts' new package, `core/storefront-client`, both compute vocabulary packages,
the VM storefront (`domains/vms/storefront`), the API-credit storefront
(`domains/apicredits/storefront`), bare metal's storefront where a kit signature
changes, their tests, `docs/development/ARCHITECTURE.toml`,
`docs/guidance/repository/production-code.md`, `docs/development/ARCHITECTURE.md`,
`openspec/specs/market-composition/` and
`openspec/specs/storefront-publication/architecture.md`.

No chart, image, Compose stack, configuration
key or persisted record changes. The provisioning service, the site authority, the
registry and the buyers are not changed.

Compatibility is read against `marketplace-v0.4.0`, the newest release tag. It
carries the `storefront` image and the distributions this change edits, the
API-credit storefront's among them. What is owed to it is the design's Q12; the
provisional answer is that nothing a deployment holds changes, and every moved import
and converged refusal takes its package's version bump and no compatibility path. The
API-credit storefront that release carries answers a listing's resume and close as
D13 describes them today, so its three changed answers are an incompatible change of
`arkhai-apicredits-storefront`, which takes a minor version.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md`: "Composition from above and below", "Kit
  areas" and "Capacity publication and multi-domain storefront composition".
- [x] Existing subsystem specification: the capabilities above, with
  `openspec/specs/market-composition/architecture.md` and
  `openspec/specs/market-composition/testing.md`.
- [x] `docs/guidance/repository/production-code.md`: "Route contracts and their HTTP
  binding".
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/market-composition/spec.md`, "An extracted concern leaves no
  domain-local implementation"; `docs/development/ROADMAP.md`, Goal 4.
- D2: `openspec/specs/market-composition/spec.md` and
  `openspec/specs/market-composition/architecture.md`, "Storefront composition kit";
  `docs/guidance/repository/production-code.md`, "Route contracts and their HTTP
  binding"; `openspec/specs/marketplace-identity/architecture.md`, "The admission
  core"; `docs/development/ARCHITECTURE.md`, "Kit areas".
- D3: `openspec/specs/settlement-servicing/spec.md`, "The settle wait resolves a
  settlement by its reference or its negotiation"; `docs/development/ROADMAP.md`,
  Goal 4, whose gap table loses the row.
- D4: `docs/development/ARCHITECTURE.md`, "Repository layers" and "Kit areas";
  `openspec/specs/market-composition/architecture.md`, "Package ownership" and
  "Storefront composition kit"; `docs/development/ARCHITECTURE.toml`, which loses the
  four rows.
- D5: no permanent destination — it says which change owns a move, which the change
  index and `docs/development/ARCHITECTURE.toml`'s owner fields record while both are
  open.
- D6: `openspec/specs/market-composition/spec.md`, "Role-owned executable
  composition" and "Cross-cutting storefront runtime is kit-owned";
  `openspec/specs/market-composition/architecture.md`, "Frozen storefront registry and
  executable ownership"; `docs/development/ARCHITECTURE.md`, "Composition from above
  and below".
- D7: no permanent destination — `docs/development/ARCHITECTURE.toml` names the
  exception's owner, and `openspec/specs/market-composition/architecture.md`,
  "Storefront composition kit", already records the divergence.
- D8: the specification that owns each converged behaviour, named with the design's
  Q5; the rule itself is `docs/guidance/engineering/implementation.md`, "Composition
  from one component", and needs no new home.
- D9: `openspec/specs/market-composition/testing.md`, for the API-credit storefront's
  startup proof; the other items remove code and leave nothing to describe.
- D10: no permanent destination — `docs/development/ARCHITECTURE.md`, "Composition
  from above and below" and "Kit areas", already use the term so.
- D11: no permanent destination — the change's verification states it.
- D12: no permanent destination — the change index's "Depends on" records it.
- D13: `openspec/specs/market-composition/spec.md`, beside "Storefront deal controls
  are kit-owned route services";
  `openspec/specs/storefront-publication/architecture.md`, "Durable seller close";
  `openspec/specs/api-credits/spec.md`, if the design session adds the scenario.
