# Own the storefronts' settlement evidence in the kit

## Why

Goal 4 is a market domain that is a composition of kit: codecs, a contract and
configuration. The settlement runtime is kit-owned: `kit/settlement-runtime` holds the
obligation journal, the servicing worker and how an administrator's settle wait
resolves a reference. Beneath it each storefront persists the same settlement facts in
a store of its own, and each reaches into the tables every storefront shares in its
own way.

- **Each domain keeps its own settlement-evidence store.** `vm_settlement_evidence`
  (`domains/vms/storefront/src/market_storefront/utils/migrations.py`),
  `api_credit_settlement_evidence`
  (`domains/apicredits/storefront/src/apicredits_storefront/utils/migrations.py`) and
  `bare_metal_settlement_records`
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/migrations.py`)
  hold the same six columns: the negotiation, the mechanism, the accepted Agreement's
  digest, the settlement reference, a status and the evidence payload. Each has its
  own repository with the same operations: save, load by negotiation, load by
  reference, record refund intent, abandon it, complete the refund, and list the
  negotiations still unsettled.
- **The three stores name the same states differently.** An accepted deal whose
  settlement is not yet verified is `pending` in two and `accepted` in the third; a
  verified one is `verified` in two and `settlement_verified` in the third. Two of the
  three admit a `failed` status that no storefront source writes.
- **The copies have drifted.** The VM and API-credit stores record refund intent only
  on verified evidence, and bare metal's records it on any record not yet refunded.
  Bare metal's marks a record refunded from three statuses, and the VM store from
  `refunding` alone. The API-credit store's check that a later write keeps the
  accepted delivery inputs sits after a `raise` and never runs
  (`domains/apicredits/storefront/src/apicredits_storefront/settlement_repository.py`,
  `SettlementRepository.store`).
- **Two domains each alter a table core owns.** The VM and API-credit baselines both
  add `obligation_ref` and `obligation_index` to core's `escrows` table, under
  differently named indexes, and each storefront's client carries the same
  `bind_escrow_obligation`, line for line.
- **The API-credit storefront records no binding on a negotiation thread.** The VM and
  bare-metal adapters copy a listing's durable binding to its thread when an opening
  is accepted (`copy_listing_binding_to_thread`,
  `core/storefront/src/core_storefront/sqlite_client.py`). The API-credit adapter does
  not, so its threads carry no origin site, offering mode, domain identity or contract
  version.
- **Where a domain may touch a shared table is unstated.** `deployment-state` says
  each composition declares its chain from core's migrations, its kits' and its
  domain's, and core's client says domains subclass it to read their own tables. No
  document says whether a domain's chain may alter a shared table, or whether a
  domain's query may join one.

Marketplace 0.3.0 and 0.4.0 both carry all of this: the three tables in today's shape,
the obligation columns under two index names, and API-credit threads without a
binding.

## What Changes

- **One kit-owned store holds every storefront's settlement evidence**, under one
  status vocabulary and one set of transitions. The three domain stores and their
  repositories go (design D2).
- **A released database rolls forward.** Every evidence row a 0.3.0 or 0.4.0
  storefront wrote is carried into the store by a migration after the baselines, and
  no database is reset or started fresh (D8).
- **The obligation columns and their accessor are declared once**, by the shared
  storefront migrations and the shared client (D3).
- **The API-credit storefront records a thread's binding when it accepts an opening**
  (D4).
- **The rule for shared tables is stated**: which package declares a table every
  storefront holds, and what a domain's chain and client may do to it (D1, D3).
- **Nothing about request authentication is in it.** Every storefront admits its
  requests through one admission core, which `kit/storefront` installs (D5).
- **The `core/storefront` contracts carve-out is not in it.** That and its four layer
  exceptions are `kit-owned-storefront-shell`'s (D6).

The store's home, columns and vocabulary, how each released database's rows are
carried, where a domain may touch a shared table, whether the shared client leaves the
role package, how an existing API-credit thread gains its binding, and the order
against `unify-vm-and-bare-metal-storefronts` are open in the design's "Open
Questions".

## Capabilities

### Modified Capabilities

- `market-composition`: one kit-owned settlement-evidence store, and what of an
  evidence record stays the domain's.
- `deployment-state`: which package declares a table every storefront holds, and what
  a domain's chain adds to its database.
- `vm-storefront-fulfillment`, `api-credits`, `physical-provisioning`: each domain's
  settlement evidence is a record of the kit's store.
- `api-credits`: an accepted opening's thread carries its listing's binding.

`.openspec.yaml` sets `skip_specs` until the design session settles the open
questions. The requirements a design would modify, by title:

- `market-composition`: "Core evidence shape and domain payload ownership", which
  makes an evidence record's status domain-defined and forbids prescribing its
  transitions. "An extracted concern leaves no domain-local implementation" is
  applied, not changed.
- `deployment-state`: "Domain payment persistence is role-owned" and
  "Composition-owned migration ordering".
- `vm-storefront-fulfillment`: "VM evidence and delivery progress are not payment
  escrows".
- `api-credits`: "API-credit settlement evidence has independent persistence".
- `physical-provisioning`: "Bare-metal evidence is independent of escrow rows".
- `storefront-publication`: "A listing's origin site is not its admission authority",
  whose scenario "An unbacked listing enters a negotiation" is made true of API
  credits and not changed.

The three domain requirements each say an incompatible evidence schema requires an
explicit database reset. That sentence is replaced: state rolls forward (D8).

### New Capabilities

None.

## Non-Goals

- Request authentication, a storefront's trust wiring, and its route declarations.
  The admission core is `kit/authenticated-requests`'s, the route declarations follow
  `kit-owned-storefront-shell`'s route set, and the API-credit storefront's
  administrator trust is `complete-service-identity-lifecycle`'s (D5).
- The three copies of the buyer-filter parsing on the administrator's negotiation
  list, one in each storefront's route. They are route code and go with
  `kit-owned-storefront-shell`'s route set (D5).
- Carving `core/storefront`'s contracts out of the role's composition, and the four
  layer exceptions. That is `kit-owned-storefront-shell`'s (D6).
- The buyer-facing settle status route resolving its reference through the kit. That
  is `kit-owned-storefront-shell`'s; one evidence store makes it a call to one lookup.
- Each domain's evidence payload. `vm.settlement-evidence.v1`, the `vm.delivery-facts`
  document inside it, `api_credits.settlement-evidence.v1` and bare metal's payload
  are versioned documents of their domains and are carried as stored (D2, D8).
- Each domain's delivery and issuance progress: `vm_delivery_records`,
  `api_credit_issuance_progress`, `bare_metal_fulfillment_lifecycle` and the tables
  beside them stay their domains' (D1).
- Bare metal's storefront program, its routes and its admission module, which
  `unify-vm-and-bare-metal-storefronts` deletes. Bare metal's tables are in scope
  (D7).
- The obligation journal, the servicing worker and the escrow fields of the shared
  carriers, which are `move-escrow-into-alkahest`'s.
- Renaming the `required_attributes` key on the administrator reserve request and the
  evaluate-settle response. It is recorded as unowned in the change index.
- Evidence from a real host or a GPU (D10).

## Dependencies and Related Changes

- **No dependency** (D9). The kit already installs the admission core and resolves a
  settlement reference over injected lookups, and nothing the storefront shell lands
  is needed to move a table.
- **Named `kit-owned-storefront-auth-and-persistence` until 2026-12-11**, the name
  archived changes cite it by.
- **`kit-owned-storefront-shell` took the storefront contracts carve-out and its four
  layer exceptions** from this change on 2026-12-11 (D6). Its carve-out leaves the
  role's persistence, migrations and identity authority in `core/storefront`, which is
  what the design's Q4 starts from.
- **Took the roadmap's unowned Goal 4 gap** on the three settlement-evidence tables,
  and **the change index's unowned item** on the API-credit thread binding (D2, D4).
- **`unify-vm-and-bare-metal-storefronts` puts VM's and bare metal's tables in one
  database.** Neither change gates the other; the order, and one migration shape that
  holds in either order, is the design's Q6 and that change's persistence question.
- **`compose-one-alkahest-fulfillment-step`** names `api-credits`' "API-credit
  settlement evidence has independent persistence" among the requirements it modifies.
  Whichever lands second reverifies against the other.
- **`move-escrow-into-alkahest`** moves escrow out of the shared carriers. The
  obligation columns of D3 sit on the `escrows` table it would re-home; whichever
  lands second reverifies against the other (Q3).
- **Builds on**, all archived: `kit-owned-settlement-runtime` (the journal, the worker
  and the conditional-escrow port), `add-database-migration-commands` (the migration
  chains, their baselines and their floor), `redesign-authenticated-requests` (the
  admission core every storefront admits through), `encapsulate-capacity-backing` (the
  API-credit listing's durable binding) and `multi-domain-storefront-composition` (the
  listing and thread bindings).

## Impact

`kit/settlement-runtime`, or the kit the design's Q1 names, which gains the store and
its migrations; `core/storefront` (`sqlite_client.py`, `migrations.py`);
`domains/vms/storefront` (`utils/migrations.py`, `utils/sqlite_client.py`,
`payment_repository.py` and its callers); `domains/apicredits/storefront`
(`utils/migrations.py`, `utils/sqlite_client.py`, `settlement_repository.py`,
`negotiation_runtime.py` and their callers); `domains/bare_metal/storefront`
(`migrations.py`, `sqlite_client.py` and its callers); each storefront's migration
chain tests and floor-fixture tests; `docs/development/ARCHITECTURE.md`,
`docs/development/DEPLOYMENT_AND_CONFIG.md`, `docs/development/ROADMAP.md`,
`docs/guidance/repository/service-databases.md` and `docs/operator-handbook.md`. The
registry, compute provisioning, the API-credit service and every buyer are not
changed.

Compatibility is owed to `marketplace-v0.4.0`, the newest release tag, and through it
to `marketplace-v0.3.0`, every storefront chain's floor (D8).

- **Persistence.** A 0.3.0 or 0.4.0 storefront database upgrades in place through its
  migration command. Every evidence row is carried with its payload as stored, and the
  migration refuses the whole conversion, changing nothing, where a row cannot be
  carried. What the three chains append is the design's Q2.
- **Wire.** No route's path, model or authentication changes. The status a settle
  response reports is each route's own and is not the store's column.
- **Interfaces.** The Python names of the three repositories and of
  `bind_escrow_obligation`'s home change with their packages' version bumps; before
  1.0.0 no interface owes backward compatibility
  (`docs/guidance/repository/package-versions.md`, "Before 1.0.0").
- **Configuration and deployment.** Unchanged. Each storefront keeps its migration
  command and its phase.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md`: "Authority boundaries" and "Settlement
  servicing".
- [x] Existing subsystem specification: the capabilities above.
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `docs/development/ROADMAP.md`, Goal 4, its current state and its gap table;
  `docs/guidance/repository/service-databases.md`.
- D2: `openspec/specs/market-composition/spec.md` and its companion;
  `openspec/specs/vm-storefront-fulfillment/spec.md`,
  `openspec/specs/api-credits/spec.md` and
  `openspec/specs/physical-provisioning/spec.md`;
  `docs/development/ARCHITECTURE.md`, "Settlement servicing".
- D3: `openspec/specs/deployment-state/spec.md` and its companion, "State ownership";
  `docs/guidance/repository/service-databases.md`.
- D4: `openspec/specs/api-credits/spec.md`.
- D5: no permanent destination — `openspec/specs/marketplace-identity/architecture.md`,
  "The admission core", and `docs/development/ARCHITECTURE.md`, "Marketplace
  identity", already state it.
- D6: no permanent destination — it says which open change owns a piece of work,
  which the change index records while both are open.
- D7: no permanent destination — it follows from
  `unify-vm-and-bare-metal-storefronts`' decision that one compute storefront program
  remains, which that change promotes.
- D8: `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup";
  `openspec/specs/deployment-state/migration-chains.md`; `docs/operator-handbook.md`,
  "Upgrading a deployment".
- D9: no permanent destination — the change index records what gates a change.
- D10: no permanent destination — it says what evidence this change's proof needs,
  which is nothing of the system.
