## Why

Escrow is Alkahest's model, but it still sits in shared carriers. `SettlementObligation` carries `claimant`, `claimant_principal`, `expiration_unix` and `conditions` as if they were universal. `MechanismRegistration` has escrow-shaped hooks: `client_factory` returns a `ConditionalEscrowClient`, and `accepted_obligation_builder` builds obligations. Core buyer orchestration carries `accepted_escrow_proposal`. This was §1 of `settle-through-arkhai-payments`, deferred there because extraction touches persisted negotiation and obligation records and the shared runtime.

## What Changes

- Escrow fields leave `SettlementObligation` and core buyer orchestration and become Alkahest's `settlement_data` and option params.
- `ConditionalEscrowClient`, the obligation journal and the servicing jobs become a library used internally by Alkahest and contact exchange. Domains and core stop driving a servicing lifecycle. Each mechanism's settle stage (see `route-settlement-by-mechanism`) calls into it.
- `MechanismRegistration` shrinks to publication, readiness and buyer compatibility. `client_factory`, `accepted_obligation_builder` and `settlement_verifier` leave it. Each registration declares a typed resource model, replacing the untyped `resources: Mapping[str, Any]` bag.
- The legacy path for negotiations without a `SettlementOption` is deleted. Every accepted deal has an Agreement.
- The Agreement becomes a deal's complete settlement input: an Alkahest option carries its
  release condition and the Agreement its escrow expiry, so each party derives the plan,
  the escrow terms, and the obligation identity from the Agreement alone, and the accept
  reply carries nothing derivable from it. `unbacked-bare-metal-listings` removes the
  reply's `accepted_escrow_terms` and has the buyer derive its escrow and compare it with
  the seller's plan; this is the end state that design records.
- One opening rule for the compute storefronts' settlement selection, handed over
  2026-10-27 by `resolve-compute-family-findings`' design (its decision D1). The VM
  storefront requires an opening to state its settlement selection inside the proposal
  (`settlement_stages.py`'s `resolve_proposal_stage`); the bare-metal storefront projects
  an Alkahest selection from the escrow carrier and refuses one stated beside it
  (`negotiation_runtime.py`'s `exact_selection`). The shared end-to-end compute deal
  stages therefore ask each domain's driver which opening to send
  (`compute_deal_stages.py`'s `opening_selection`). With escrow fields as option
  parameters and the Agreement as the complete settlement input, both storefronts take
  one opening shape and the driver hook goes.
- Rename the kit/site quota ledger's `escrow_uid` correlation API/persistence coordinate to a neutral name with its owning ledger and all consumers changed together. Credits issuance currently supplies its negotiation-derived fulfillment ID there, not an escrow or grant alias; domain-local renaming must not create another compatibility projection. This includes shared capacity `deal_ref` consumers, not just the credits service.
- Escrow-shaped code leaves the foundation kits and the buyer core, so that no kit
  other than Alkahest's holds Alkahest in its scope
  (`docs/guidance/repository/package-layers.md`, "Where the current tree diverges"):
  - `kit/policy/src/market_policy/scalar_policies.py` splits. The scalar-amount half — bisection,
    listed price, counter guards, wire-amount parsing, `selected_settlement_artifact`
    — is mechanism-neutral (Arkhai payments uses it; contact exchange declines it)
    and stays in `kit/policy`. The escrow-kind half — `proposal_escrow_kind`, whose
    function-local `market_alkahest.address_to_slot` import is `kit/policy`'s only
    upward edge, `_escrow_kind_lookup_keys`, `_normalize_demands_for_chain`,
    `_normalize_selected_demand`, `_accepted_escrow_for_proposal`,
    `make_escrow_kind_dispatch_middleware`, and the verbatim-extraction compatibility
    shim — moves to `market_alkahest.policies`.
  - `core_buyer.negotiation_client` builds its chain with
    `make_escrow_kind_dispatch_middleware(policies_by_kind, chain_config_paths=…)`:
    the buyer core dispatches policy by Alkahest escrow kind and threads chain
    configuration paths to do it. Per-kind dispatch is one case of dispatch by the
    selected settlement option, which the shrunken `MechanismRegistration` carries:
    `kit/policy` owns a registration-keyed dispatch middleware, the Alkahest
    registration contributes the kind resolver, and `core_buyer` composes from
    installed registrations without knowing chains.
  - `kit/alkahest/src/market_alkahest/aggregation.py`'s `resolve_best_price_timeout` imports
    `market_config` function-locally to read `[aggregation].best_price_timeout` from
    the user's configuration — the kit's only upward edge, with one consumer,
    `arkhai_vms_buyer/aggregation.py`. The buyer resolves the timeout and passes it;
    the kit stops reading configuration. The same module registers
    `market.buyer_aggregation_policies` entry points, so a mechanism kit every
    package imports is also a buyer-side extension; whether the policies move to
    the Alkahest buyer plugin is decided with the resource-model work above.
  - `core_storefront`'s `refund.py`, `token_transfer.py`, and `escrow_identity.py`
    are Alkahest and EVM helpers in the storefront role package, the first two
    importing `market_alkahest.schemas` and `web3` without declaring them. They move
    to `kit/alkahest`, in coordination with `kit-owned-storefront-shell`, whose
    carve-out of what the kits import decides what remains of `core_storefront`.
  - The Alkahest client factory, `kit/storefront/src/market_storefront_kit/alkahest_clients.py`, and the
    `build_alkahest_clients` callback on `core_storefront.app_lifecycle`, become
    the Alkahest registration's typed resource model, and this change lands the
    lifespan step that builds it. `kit-owned-storefront-shell` builds no resource
    mechanism in its place (its D7); it removes the kit's eager factory
    `build_alkahest_clients` and `core_storefront.app_lifecycle`, neither of which
    has a production caller.
  - The VM storefront's `escrow show` command builds its chain client by hand
    (`domains/vms/storefront/src/market_storefront/groups/escrow.py:384-399`),
    repeating the four steps of the factory's per-chain constructor
    (`kit/storefront/src/market_storefront_kit/alkahest_clients.py:89-98`). It
    constructs through the moved factory instead. The factory loads the Alkahest SDK
    inside a function (`_load_dependencies`, `alkahest_clients.py:38-51`) with no
    comment giving the reason; where the factory lands, the load moves to module
    level or its reason is recorded. Both are leftovers of
    `kit-storefront-composition-seam`, archived 2026-12-11.
  - `market_core.schemas`'s Alkahest-named escrow fields leave with
    `SettlementObligation`'s, which the first bullet above already moves.
  - `kit/config`'s settlement migration (`market_config/settlement_migration.py`)
    encodes the meaning of `[Settlement.alkahest.address_books]` — which chain a
    retired address-book key served, and when that is ambiguous — while `kit/alkahest`
    owns the table and refuses the retired keys. Handed over 2026-10-28 by
    `resolve-compute-family-findings`' closeout: the design decides whether the
    Alkahest half of the migration moves to `kit/alkahest`, leaving `kit/config` the
    mechanism-neutral steps.
- The VM listing and negotiation specializations stop importing `kit/alkahest`,
  since neither carries a mechanism in its name and so neither may know one
  (`docs/guidance/repository/package-layers.md`, "Scope"):
  - `arkhai_vms_listings` types `accepted_escrows` with `AcceptedEscrow` and
    `EscrowDemand` and resolves `ERC20TokenMetadata` through
    `resolve_token_cached` in `models.py` and `resources.py`, and reads
    `accepted_token_address` and `primary_rate_value` in `pricing.py` and
    `buyer_cli.py`.
  - `arkhai_vms_negotiation`'s `policies.py` validates an `EscrowProposal` and
    normalizes it against the listing's accepted escrows through a
    function-local import.
  - Each reaches the escrow-shaped data through the Alkahest registration or the
    VM settlement codec, which legitimately knows its mechanism. The listing's
    wire shape is unchanged; removing escrow from it is
    `drop-escrow-from-shared-wire`'s. `enforce-package-layers`'s exceptions table
    carries both edges under this change, and the rows are deleted when the
    imports are.
- The `api` family's buying library for Alkahest,
  `domains/api/buying-alkahest`, holds three buyer modules that belong with the
  mechanism: `escrow_selection.py`, `escrow_client.py`, and `chains.py`. The VM
  buyer has its own versions of the first two in `domains/vms/buyer`:
  `escrow_selection.py` is a copy apart from its lazy imports, and six of
  `escrow_client.py`'s seven functions are the same, while the family's
  settlement payload builder sends the chain name, the VM buyer's does not,
  and the family's codec class is its own. Two things keep them out of
  `kit/alkahest` today: `escrow_selection.py` imports `kit/policy`, whose
  escrow-kind half imports `kit/alkahest`, so the move would close a cycle
  between the two kits until that half leaves `kit/policy` (above); and
  `chains.py` reads the user's configuration file, which `package-layers.md`
  names as misplaced in a kit, the kind of read this change removes from
  `kit/alkahest`. The design decides where they go, weighing the placement
  against the order of the `scalar_policies.py` split, including whether a
  buyer-side Alkahest kit should hold them, which would avoid the cycle but
  needs the rule that one kit holds a mechanism's scope amended.

## Capabilities

### Modified Capabilities

- `settlement-servicing`: becomes a library owned below the Alkahest and contact-exchange kits.
- `settlement-configuration`: hooks are reduced, and resources are typed.
- `buyer-orchestration` / `negotiation-protocol`: escrow-free outcomes.

## Non-Goals

- Changes to the listing and registry wire format (`drop-escrow-from-shared-wire`).

## Dependencies

- `route-settlement-by-mechanism` (archived 2026-10-09): stages must exist before the escrow branch they replace can be removed.
- Took two small code leftovers from `kit-storefront-composition-seam` when it was archived as delivered on 2026-12-11; "What Changes" lists them with the client factory.
- `compose-one-alkahest-fulfillment-step` (Goal 4, ready for design) puts the Alkahest seller's fulfillment step, from an adopted obligation to a bound fulfillment, in `kit/alkahest`, and removes `SettlementJobCoordinator` and the VM and API-credit storefronts' own submission code. Neither change waits for the other. Landed first, it leaves this change one fulfillment step to move inside the mechanism and no coordinator; landed second, it writes that step beside a journal that is already Alkahest's. This change's design is written against whichever state it finds.

## Compatibility

There is no backwards-compatibility promise. Persisted negotiation and obligation schemas are rebuilt rather than migrated.
