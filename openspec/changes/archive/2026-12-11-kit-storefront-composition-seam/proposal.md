## Disposition (2026-12-11)

Archived as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review. Below this section is the proposal as written in August 2026, annotated where it no longer holds.

**Delivered.** The change landed on 2026-08-15 in one commit, `d858d8ac6`. It created the `kit/storefront` distribution (`arkhai-kit-storefront`, imported as `market_storefront_kit`), moved the stale-negotiation watchdog and Alkahest chain-client construction into it, composed the VM, API-credit and bare-metal storefronts onto both, and deleted both domains' copies of each. Every marketplace release tag, `marketplace-v0.2.0` through `marketplace-v0.4.0`, contains that commit.

**Its two requirements.** The same commit wrote both requirements into `openspec/specs/market-composition/spec.md` by hand, under the two titles the delta used and in other words, so the original delta could not merge: the archive refuses to add a requirement whose title is already there. The archive merges one corrective delta in its place. It modifies "Cross-cutting storefront runtime is kit-owned" in the three places where the permanent text had gone stale or was too narrow, and leaves "An extracted concern leaves no domain-local implementation" as it stands (`design.md`, "Disposition of the original delta requirements").

**The two proving concerns today.** Both mechanisms are in `kit/storefront` and all three storefronts compose them, each through a later mechanism than the one this change shipped:

- *The watchdog.* Each storefront calls the kit's sweep, `sweep_stale_negotiations` (`kit/storefront/src/market_storefront_kit/negotiation_watchdog.py:102`), from a step held by the kit's loop controller: VM at `domains/vms/storefront/src/market_storefront/lifecycle_steps.py:115`, API credits at `domains/apicredits/storefront/src/apicredits_storefront/lifecycle_steps.py:143`, bare metal at `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/lifecycle_steps.py:167`. The loop this change shipped, `run_negotiation_watchdog` (`negotiation_watchdog.py:171`), has no production caller since 2026-10-20 (`ed8eaddd4`).
- *The chain factory.* Each storefront hands the kit's per-chain constructor, `alkahest_client_constructor` (`kit/storefront/src/market_storefront_kit/alkahest_clients.py:61`), to the Alkahest chain probe, `AlkahestChainProbe` (`kit/alkahest/src/market_alkahest/chain_probe.py:208`), which constructs each chain's client and isolates one chain's failure from the others (`chain_probe.py:326`). The eager factory this change shipped, `build_alkahest_clients` (`alkahest_clients.py:103`), has no production caller since 2026-10-27 (`704ad0b7c`).

**Leftovers, and who owns them.** Nothing this change promised is unbuilt. Five small pieces of code remain, each noted on the open change that owns its area:

| Leftover | Owner |
|---|---|
| `run_negotiation_watchdog`, the two policy fields only it reads (`initial_delay_seconds` and `log_loop_start`, `negotiation_watchdog.py:46-47`), and the tests that drive it (`kit/storefront/tests/unit/test_negotiation_watchdog.py:219-311`): no production code calls the loop | `kit-owned-storefront-shell`, which moves loop registration into the kit composition root |
| `build_alkahest_clients`: no production code calls it | `kit-owned-storefront-shell`, whose design settles where the chain clients are built |
| A function-level import with no recorded reason, `from contextlib import asynccontextmanager` at `kit/storefront/src/market_storefront_kit/composition.py:125` | `kit-owned-storefront-shell`, which rewrites that assembly |
| The VM storefront's `escrow show` command builds its chain client by hand (`domains/vms/storefront/src/market_storefront/groups/escrow.py:384-399`), repeating the four steps of the kit's constructor (`alkahest_clients.py:89-98`). It predates the extraction, which did not touch it | `move-escrow-into-alkahest`, which moves the factory into `kit/alkahest` |
| The factory loads the Alkahest SDK inside a function, `_load_dependencies` (`alkahest_clients.py:38-51`), with no comment giving the reason | `move-escrow-into-alkahest`, with the factory |

`kit/storefront` carries two divergences `docs/development/ARCHITECTURE.toml` records, neither owned by this change: its dependency on `core/storefront`, owned by `kit-owned-storefront-auth-and-persistence`, and its dependency on `kit/alkahest`, owned by `move-escrow-into-alkahest`.

## Why

The architecture's layering is core for what applies to every domain, kit for composable
functionality many domains share, and the domain layer for instantiating and configuring
kit. The storefront role does not follow it: the cross-cutting machinery a storefront
needs lives in the domain layer, so each domain reimplements it.

Measured 2026-08-06 across the eight cross-cutting storefront concerns:

| Concern | VM | API credits | Bare metal |
|---|---|---|---|
| `sync_negotiation` | 914 | 609 | — |
| `settlement_jobs` | 368 | 274 | — |
| `capacity_client` | 556 | 217 | — |
| `failure_policy` | 392 | 182 | — |
| `claims_runtime` | 224 | 128 | — |
| `publication_service` | 215 | 193 | — |
| `negotiation_watchdog` | 138 | 110 | — |
| `alkahest_service` | 65 | 58 | — |

Roughly 2,870 lines against 1,770 — two parallel implementations differing mainly in
which codecs they call. Bare metal has none of them, which is why its storefront is
1,930 lines against the VM storefront's 14,408: not simpler, incomplete.

*2026-12-11:* the table and these sizes are the measurement of 2026-08-06. At `57bfb49bd` six of the eight module names exist in no storefront; `capacity_client.py` and `publication_service.py` remain as modules in the VM and API-credit storefronts. The storefront packages measure 87 files and 22,870 lines (VM), 45 and 9,164 (API credits), and 48 and 15,196 (bare metal).

The cost compounds. Every defect fixed in one copy stays live in the other, and every
new cross-cutting capability must be built once per domain or silently skip the domains
that lack it.

This change does not extract the machinery. It establishes the seam that extraction
lands on, and proves it with the two smallest concerns — the ones whose duplication is
least arguable — before the 914-line one.

## What Changes

- Define where a kit-owned storefront runtime sits in the layering, what a domain
  supplies to it, and how a domain composes it, extending the injected-contract shape
  `storefront-domain-parameterization` establishes.
- Move `negotiation_watchdog` and `alkahest_service` into kit and compose all three
  domains onto them, removing both domain-local copies rather than leaving one behind.
- Give bare metal these two concerns by composition; its storefront composes the shared watchdog and chain factory rather than carrying either.
- Establish the pattern each later extraction follows: kit owns the mechanism, the
  domain supplies codecs and configuration, and no domain-local copy of an extracted
  concern survives the change that extracts it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `market-composition`: cross-cutting storefront runtime is kit-owned and composed by a
  domain, rather than reimplemented per domain; a concern moved into kit leaves no
  domain-local implementation behind.

## Non-Goals

- Do not extract negotiation, settlement, capacity, or publication. Those are the three
  changes that follow, and attempting them here is what would make this change
  unreviewable.
- Do not change any observable behavior. A domain's negotiation timeouts, watchdog
  intervals, and chain client construction must behave identically before and after.
  *2026-12-11:* one behaviour changed, deliberately: the API-credit watchdog's cadence
  went from a hard-coded 15 seconds to its configured interval, 60 seconds by default
  (`design.md`, "Implementation and drift record (2026-08-15)").
- Do not restructure domain package layouts. A composed domain gets small on its own;
  relocating directories for tidiness is churn with no capability behind it.
- Do not build the bare-metal deployable stack or e2e coverage —
  `bare-metal-and-credits-domain-stacks` delivers those once the concerns exist.
  *2026-12-11:* the stacks and the per-domain deal paths exist, delivered by
  `bare-metal-and-credits-domain-stacks` (archived 2026-12-11, delivered in part) and
  `bare-metal-mock-provisioned-deal`.
- Do not change `core`. This is kit-layer work; core keeps carrying only what applies to
  every domain.

## Impact

- Affected code: new kit modules for the two concerns; `domains/vms/storefront`,
  `domains/apicredits/storefront`, and `domains/bare_metal/storefront` composition roots
  and their removed local copies.
- Affected tests: kit unit suites for the extracted concerns; each domain's suites for
  behavior preservation; the shared conformance path.
- Affected packaging: a kit package gains modules; domain wheels lose them. Build
  targets and Dockerfile wheel refresh entries follow.
- Not affected: core, provisioning, registry, wire contracts, persistence, deployment
  topology.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md` — the kit-layer description, on what the
      storefront role composes rather than implements.
- [x] Existing subsystem specification — `openspec/specs/market-composition/spec.md`.
- [ ] New subsystem specification — none.

### Knowledge to promote

- Cross-cutting storefront runtime is kit-owned and composed, and an extracted concern
  leaves no domain-local implementation — `openspec/specs/market-composition/spec.md`.
- The seam's shape: what kit owns, what a domain supplies —
  `openspec/specs/market-composition/architecture.md`.

## Dependencies and Related Changes

- Depends on `storefront-domain-parameterization`, whose injected-contract shape this
  seam extends. Extracting a concern that reaches a contract from module scope would
  move the problem into kit.
- Prerequisite for `kit-owned-negotiation-runtime`,
  `kit-owned-settlement-runtime`, and `kit-owned-capacity-and-publication`, each of
  which lands on this seam.
  *2026-12-11:* `kit-owned-settlement-runtime` did not wait for the seam: it was archived
  on 2026-08-10, five days before this change landed.
- `bare-metal-and-credits-domain-stacks` consumes all four.
  *2026-12-11:* the stacks and the per-domain deal paths that change was to build on the
  four exist, delivered by it (archived 2026-12-11, delivered in part) and by
  `bare-metal-mock-provisioned-deal`.
- Independent of every Goal 1, 2, 3, and 5 change; touches no capacity, negotiation, or
  settlement behavior.
  *2026-12-11:* not of every one: `storefront-domain-parameterization`, which the first
  item depends on, is a Goal 3 change.
