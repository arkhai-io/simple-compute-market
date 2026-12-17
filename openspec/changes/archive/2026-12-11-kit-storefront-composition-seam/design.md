# Design

Archived 2026-12-11 as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review. "Context" through "Open Questions" below are the design as written in August 2026: "Context" describes the system before the change, the decisions describe the plan, and "Implementation and drift record (2026-08-15)" describes what was built. Notes dated 2026-12-11 say where the code differs today, and "Disposition of the original delta requirements" at the end says where each requirement's rule lives.

The change landed on 2026-08-15 in `d858d8ac6`, and its two requirements were written into `openspec/specs/market-composition/spec.md` by hand in that commit. Of its two proving concerns, the storefronts use the watchdog's sweep under the kit's loop controller, and hand the chain factory's per-chain constructor to the Alkahest chain probe in `kit/alkahest`; the loop and the eager factory this change shipped have no production caller. Those two functions, one function-level import, the factory's unexplained lazy SDK load, and the VM storefront's hand-built chain client in `escrow show` are the leftovers, each with its owner in `proposal.md`, "Disposition (2026-12-11)".

## Context

Verified 2026-08-06; re-verify before implementing.

- Storefront implementation sizes: `market_storefront` 60 files / 14,408 lines;
  `apicredits_storefront` 33 files / 3,786 lines; `arkhai_bare_metal_storefront` 14
  files / 1,930 lines.
- API credits reimplements eight VM storefront concerns; bare metal carries none of the two this change extracts and composes both from `kit/storefront`.
  *2026-12-11:* these sizes and the count of eight are the measurement of 2026-08-06
  (`proposal.md`, the note under its table, gives today's).
- Kit packages carry almost no domain vocabulary already: `kit/policy`, `kit/identity`,
  `kit/fulfillment`, `kit/config`, and `kit/alkahest` have none at all. The layering
  discipline holds where kit has been used; the problem is the concerns that never
  reached it.
- `market-composition`'s "From-below kit dependencies" already requires kit to depend
  downward only, so extraction must not introduce a kit dependency on a domain or a
  deployed service.
- All three domains already pass `assert_domain_conformance`, which exercises six codecs
  and declared capabilities "without assuming a repository layout."

## Goals / Non-Goals

**Goals:** one place where the seam is defined; two concerns through it; a repeatable
pattern.

**Non-Goals:** the six larger concerns, behavior change, layout churn, core changes.

## Decisions

### Prove the seam on the smallest concerns, not the most valuable

`sync_negotiation` is 914 lines and the biggest prize. It is the wrong place to discover
that the seam is shaped wrong.

`negotiation_watchdog` (138 versus 110 lines) and `alkahest_service` (65 versus 58) are
small enough to read side by side, and their duplication is least arguable — a stale
thread sweep on an interval, and chain client construction from configuration. If the
seam cannot carry those cleanly, that is worth learning in a day rather than after a
900-line move.

### Kit owns the mechanism; the domain supplies codecs and configuration

The division that makes extraction tractable: kit owns control flow, persistence
interaction, retry and idempotency, and lifecycle. The domain supplies its contract, its
configuration values, and anything requiring domain semantics.

The test for whether something belongs in kit is whether two domains' implementations
differ **only** in which codec they call and which configuration key they read. Where
they differ in control flow, that difference is either genuine domain specificity — and
stays in the domain — or an unintended divergence between two copies, which is a finding
to record rather than a difference to preserve.

That second case is the one to watch. Two hand-maintained implementations of the same
concern will have drifted, and extraction forces a choice about which behavior is
correct. Making that choice silently is how a refactor becomes a behavior change.

### No copy survives the change that extracts it

The tempting incremental path is to extract into kit, move one domain, and leave the
others on their copies "for now." Rejected: it takes the implementation count from two
to three and defers the only outcome that has value.

So each extraction moves every domain that has the concern, and gives it to every domain
that does not. That is what makes an extraction independently valuable rather than
setup for a later payoff.

### Behavior preservation is the acceptance criterion, and drift is a finding

A domain's watchdog interval, timeout semantics, and chain client construction must
behave identically after. Where the two copies already disagree, the extraction records
which behavior was chosen and why, rather than quietly adopting whichever implementation
was read first.

### Implementation and drift record (2026-08-15)

The implementation uses one `kit/storefront` distribution. Its composition
object carries the exact validated contract, immutable service
build/start/stop callbacks, ordered routers and middleware, and app metadata.
The kit checks contract object identity across the app and lifespan container;
there is no module-global domain fallback.

*2026-12-11:* the composition object differs today in two ways. It also carries
the frozen domain registry and the selected binding
(`kit/storefront/src/market_storefront_kit/composition.py:63-72`), which
`multi-domain-storefront-composition`'s merge added on the same day. And its
route contribution carries no middleware: `StorefrontRouteHooks` holds the
ordered routers, the admission core every one of their routes admits through,
and the paths served unauthenticated (`composition.py:49-60`), and the builder
wraps the application in that core (`composition.py:179-200`). The middleware
field was removed on 2026-11-30 (`54c42b687`). The identity checks stand
(`composition.py:79-84`, `119-123`, `142-146`).

The Alkahest copies agreed on failure isolation but differed in readiness
inputs. VM required both wallet address and private key; API credits required
only its private key. The shared factory therefore owns network/address
resolution, construction, and per-chain warning/skip control flow, while each
root contributes its own missing-requirements tuple. This preserves both
readiness policies. Bare metal contributes its environment-derived private key
and chain table to the same factory.

*2026-12-11:* the kit still owns network and address resolution and
construction, as the per-chain constructor `alkahest_client_constructor`
(`kit/storefront/src/market_storefront_kit/alkahest_clients.py:61-100`), and
each root still contributes its own readiness policy. The per-chain
warning-and-skip control flow is the Alkahest chain probe's since 2026-10-27
(`704ad0b7c`): each root hands the constructor to `AlkahestChainProbe`, which
isolates each chain's construction
(`kit/alkahest/src/market_alkahest/chain_probe.py:326`). The factory described
above, `build_alkahest_clients` (`alkahest_clients.py:103-152`), has no
production caller. Bare metal's private key and chain table come from its typed
settings, not from environment variables.

The watchdog copies differed in timestamp parsing, loop diagnostics, and API
credits' effective cadence: its old loop slept for a hard-coded 15 seconds
while startup reported the configured 60-second value. The shared runtime
keeps VM's tolerant timestamp parsing and per-row failure isolation. Logging
flags remain domain supplied. API credits deliberately adopts its documented
`negotiation_watchdog_interval` setting (60 seconds by default) rather than the
unreported hard-coded cadence; VM preserves its configured 60-second default,
and bare metal gains environment-supplied timeout and interval values.

*2026-12-11:* the sweep, with its timestamp parsing and per-row failure
isolation, is what the storefronts use today: `sweep_stale_negotiations`
(`kit/storefront/src/market_storefront_kit/negotiation_watchdog.py:102-163`),
called from a step each storefront holds in the kit's loop controller, which
owns the cadence since 2026-10-20 (`ed8eaddd4`). The kit's own loop,
`run_negotiation_watchdog` (`negotiation_watchdog.py:171-242`), has no
production caller, and neither have the two policy fields only it reads,
`initial_delay_seconds` and `log_loop_start`. Bare metal's timeout and interval
are typed settings
(`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/runtime.py:142-147`).

## Risks / Trade-offs

- **[The two copies have drifted and extraction picks a winner silently]** → Named
  above; needs an explicit comparison recorded per concern, not a diff glanced at.
- **[Extraction introduces a kit dependency on a domain]** → Forbidden by "From-below
  kit dependencies"; check the direction rather than assume it, since the concerns being
  moved currently import freely from their domain.
- **[Bare metal gains behavior it never had]** → Intended, and the reason it is included
  rather than deferred. But it means bare metal's suites gain coverage for machinery
  it has never run, and gaps there are findings about bare metal rather than about the
  extraction.
- **[The seam proves wrong at `sync_negotiation` anyway]** → Possible. Two small
  concerns bound the cost of learning it; revisiting the seam then is cheaper than
  designing it against the hardest case first.
- **[Packaging churn breaks a wheel build]** → Kit gains modules and domain wheels lose
  them; build targets and Dockerfile refresh entries follow, and this repository has
  been bitten by stale lockfiles before.

## Migration Plan

1. Define the seam and its composition point, extending the injected-contract shape.
2. Extract `alkahest_service`; compose all three domains; remove both copies.
3. Extract `negotiation_watchdog`; same.
4. Packaging and build-target follow-through.

Rollback is a code revert per step; no persisted state or wire surface changes.

### One kit package per concern cluster

The storefront runtime is four packages — `kit/storefront` (assembly, watchdog,
Alkahest clients), `kit/negotiation-runtime`, `kit/settlement-runtime`, and
`kit/capacity-publication` — rather than one. A package per concern cluster keeps
dependency edges narrow: a domain that has no settlement mechanism does not import
the settlement runtime, and the composition root names exactly the clusters it
composes.

*2026-12-11:* `kit/storefront` holds more than those three today — the loop
controller, the lifecycle and deal-control route services, and the trading
pause among them — and the storefront-side kits beside it also include
`kit/pool-overrides` and `kit/deal-servicing` (`docs/development/ARCHITECTURE.md`,
"Kit areas").

## Open Questions

None. Whether the VM storefront's size hid concerns worth extracting is answered:
`multi_registry_client`, `refund`, and `token_transfer` are core-owned;
`site_projection_cache` and the shell, lifecycle, authentication, and persistence
residue every storefront duplicates are the next extraction wave
(`kit-owned-storefront-shell`, `kit-owned-listing-and-fulfillment-lifecycles`,
`kit-owned-storefront-auth-and-persistence`).

*2026-12-11:* `site_projection_cache` is extracted: `share-site-projection-state`,
archived 2026-10-19, did it. The three changes named remain open.

## Disposition of the original delta requirements

The delta written with the proposal added two requirements to `market-composition`. It was not merged: on 2026-08-15 the permanent specification received both, written by hand under the same two titles and in other words, and the archive refuses to add a requirement whose title is already present. The archive merges one corrective delta in its place. Each original requirement, and where its rule lives:

| Original delta requirement | Where its rule lives |
|---|---|
| ADDED "Cross-cutting storefront runtime is kit-owned" | The permanent requirement of the same title, as the corrective delta modifies it. The original's scenario "A mechanism differs in control flow between domains" is the scenario "Existing copies have drifted" of "An extracted concern leaves no domain-local implementation"; its rule that kit depends downward only is "From-below kit dependencies" |
| ADDED "An extracted concern leaves no domain-local implementation" | The permanent requirement of the same title, reworded, which also requires that the extracted mechanism keep the domain's configured timing, terminal vocabulary, readiness, and client construction behaviour. No delta: its text holds today |

The corrective delta changes three things in "Cross-cutting storefront runtime is kit-owned" and nothing else:

- "MUST live in the storefront kit" becomes "MUST live in a kit, or in its family's kit where it speaks one market family's vocabulary". Extracted storefront mechanisms live in several kits, and one that speaks the compute family's vocabulary belongs in the family's kit (`docs/guidance/repository/family-kits.md`).
- What a domain supplies gains "the admission core its routes admit through", which the composition requires of every route contribution.
- The scenario "A new domain composes a storefront" no longer names middleware, which the composition does not take: a domain supplies "an app description, service/container lifecycle hooks, and its ordered routes with the admission core they admit through, around its validated contract".

Two sentences of the companion's "Storefront composition kit" (`openspec/specs/market-composition/architecture.md`) had gone stale the same way and were corrected by hand in the same pass: the "ordered route and middleware contribution", and that the kit places the registry in application state, which the core storefront shell does.
