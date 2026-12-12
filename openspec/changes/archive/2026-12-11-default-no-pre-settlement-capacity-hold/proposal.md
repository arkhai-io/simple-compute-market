## Disposition (2026-12-11)

Archived as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review. Below this section is the proposal as written on 2026-08-06, with one citation under "Impact" repaired on 2026-12-02, left as written. Where it does not hold today is listed here; `design.md` and `tasks.md` carry notes dated 2026-12-11 in place.

**Delivered, and carried by marketplace 0.2.0, 0.3.0 and 0.4.0.** Commit `d32b770fd` (2026-08-06) set `capacity.hold_ttl_seconds = 0` in the packaged `settings.toml` of the VM and API-credit storefronts, wrote the security justification beside each value, annotated the local profiles that keep 900, and corrected `docs/cookbooks/vllm-apicredits-seller.md`. At each of the three release tags both `settings.toml` files read 0 and the local profiles read 900. No release shipped a default of 900 or a cookbook that says 900, so no deployment has anything to migrate.

**Three storefront programs, four profiles.** The proposal's "both storefronts" are the two that carry the setting:

| Storefront | Setting | Evidence |
|---|---|---|
| VM | `hold_ttl_seconds = 0`, with the security comment | `domains/vms/storefront/src/market_storefront/settings.toml` |
| API credits | `hold_ttl_seconds = 0`, with no comment | `domains/apicredits/storefront/src/apicredits_storefront/settings.toml` |
| Bare metal | no such setting, and no acceptance hold in its composition | `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/negotiation_runtime.py`, `delivery_ports.py` |

Four committed profiles set 900, each annotated with why: `domains/vms/storefront/storefront.bob.toml` and `storefront.bob.lane.toml`, and `domains/apicredits/storefront/storefront.credits.toml` and `storefront.credits.lane.toml`; the two lane profiles were added after this change. No chart value, chart example, values schema, compose file or environment variable sets the key, so a Helm release runs at the packaged 0.

**Where a hold is placed, when one is configured.** The exposure is narrower than "Why" states. A hold costs one or two signed requests, since an opening can be accepted outright. It is placed only for a capacity-backed listing. A VM deal holds under any mechanism; an API-credit deal holds only when its selected mechanism is Arkhai payments, and an API-credit Alkahest deal never holds. The VM storefront caps the configured duration by the pool's `max_reservation_hold_seconds`; the API-credit storefront does not.

**What settlement does with no hold.** "Settlement's commit-or-reserve-fresh fallback" names a function that is gone. A compute deal's delivery adopts a live acceptance hold or reserves under the deal's settlement placement (`compute-delivery`, "A live acceptance hold is adopted"), and API-credit issuance commits a live quota hold or reserves fresh quota (`api-credits`, "Advisory negotiation checks and authoritative issuance"). "No capacity is held before the buyer's escrow settles" reads, for a deal on Arkhai payments, which has no escrow, as before its settlement is verified. A compute deal whose settlement placement finds no capacity ends as the seller's failure before anything is dispatched (`compute-delivery`, "An undelivered deal is handed to the end operation with classified evidence"); what the buyer recovers is the selected mechanism's, where "Impact" says "need a refund".

**What was lost, and who takes it.** The security comment this change wrote in the API-credit `settings.toml` was removed six days later by `47a383a78` (2026-08-12, "Complete marketplace identity and hosted settlement cutover"), before any release tag; the value stayed 0. It is not restored here: this pass edits no settings file. `offer-paid-capacity-holds` takes it, together with the three things below. That change was named `billable-capacity-reservations` when the text below this section was written.

**What passes to `offer-paid-capacity-holds`.** That change decides what `capacity.hold_ttl_seconds` becomes once a hold is charged, so it carries, as its own open questions:

- this design's open question, whether a positive value is refused outright until holds are charged, which this change leaves unanswered (`design.md`, "Open Questions");
- the fate of `capacity.hold_ttl_seconds` itself, a storefront-wide setting beside a pool tag that already caps it;
- a static check that committed configuration outside the test stacks never sets the key: nothing holds the packaged 0 or the profiles' 900 in a test today;
- the API-credit `settings.toml` comment.

"Dependencies and Related Changes" says that change "should restore a non-zero default". This change settles no such thing: whether and where a hold is enabled once it is charged is that change's to decide.

**The delta specification.** The delta as proposed, ADDED "Unfunded exclusivity is not a shipped default", was never promoted, and it is not merged as written, for three reasons. Its second sentence forbids an uncompensated hold outright, which answers the open question the design leaves open and which the four profiles would violate. Its third sentence is an obligation on a comment, unmet by the API-credit `settings.toml`. Its last scenario grants a later change a permission, which is nothing settled. It is replaced by one ADDED requirement, "Acceptance holds no capacity under shipped configuration", which states what the code does and which the archive merges into `openspec/specs/negotiation-protocol/spec.md`.

**The other knowledge to promote.** "When capacity becomes exclusive in a deal's lifecycle" is described beside the capabilities, in `openspec/specs/compute-delivery/architecture.md` and `openspec/specs/site-capacity/architecture.md`, written by later changes. The archiving pass corrected one sentence of `docs/development/ARCHITECTURE.md`, "Capacity reservation", and described the key in `openspec/specs/storefront-publication/configuration.md` (`tasks.md`, 5.9).

**Related changes, as they stand.** `negotiation-capacity-feasibility-probe` does not yet tell a buyer anything during negotiation: only a seller's round checks feasibility (`negotiation-protocol`, "Seller feasibility precedes pricing"), and whether a buyer can ask is that change's open question.

**One limit.** No end-to-end lane settles a VM deal at the shipped 0: the VM lane's settling seller runs at 900. The bare-metal lane settles every deal with no hold, through the same delivery path (`tasks.md`, 4.2).

**Never built.** Nothing this change proposed in code or configuration is left unbuilt.

## Why

Acquiring a capacity hold costs a buyer two signed HTTP requests and nothing else.
Nothing in the negotiation path gates hold placement on funds, an escrow, or any chain
interaction; there is no rate limiting anywhere in the storefront; there is no
per-buyer concurrency limit on negotiations; and a fresh buyer address is free to mint,
so per-identity throttling would not help either.

The consequence is that a single actor can hold a storefront's entire sellable
inventory indefinitely, at no cost, by negotiating, accepting, and never settling. Every
legitimate buyer is denied for as long as the attacker keeps the loop running.

Shortening the hold window does not fix this. The fraction of capacity an attacker holds
is bounded by their request rate, not by the TTL: holding everything continuously needs
roughly *reservable slices ÷ TTL* requests per second, so a shorter window only tightens
the attacker's loop while degrading legitimate settlement. The shipped default of 900
seconds and a hypothetical 10-second default are equally exploitable.

Both the VM and API-credits storefronts ship this default.

## What Changes

- Ship `capacity.hold_ttl_seconds = 0` as the default for both storefronts, so no
  capacity is held before the buyer's escrow settles. Settlement's existing atomic
  reserve — already implemented, already the documented fallback — becomes the only
  path by which capacity becomes exclusive.
- Record the reasoning in the settings themselves, as a security posture rather than a
  performance trade. The existing comment presents 0 as a latency/contention choice,
  which is how the vulnerable default survived.
- Correct operator-facing guidance that instructs sellers to enable holds.
- Keep the local end-to-end profiles at a non-zero value deliberately, so the two-phase
  reserve path stays under test coverage while production ships safe.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `negotiation-protocol`: capacity is not held before settlement unless holding is
  compensated, and a configuration that grants unfunded exclusivity is not a shipped
  default.

## Non-Goals

- Do not remove the two-phase reserve implementation. It is correct and becomes safe to
  re-enable once holds are billed; deleting it would have to be rebuilt.
- Do not build hold billing — `billable-capacity-reservations` owns that and is what
  makes a non-zero default defensible again.
- Do not add rate limiting or per-identity caps. They target identity, identity is free,
  and they would penalize a legitimate buyer without stopping an attacker.
- Do not change the settlement-time reserve, admission, matching, or scheduling.
- Do not change the local e2e profiles' behavior; their override is deliberate and
  keeps the disabled path covered.

## Impact

- Affected configuration: `domains/vms/storefront/src/market_storefront/settings.toml`
  and `domains/apicredits/storefront/src/apicredits_storefront/settings.toml` defaults;
  annotations on `storefront.bob.toml` and `storefront.credits.toml` recording why they
  override; `docs/cookbooks/vllm-apicredits-seller.md`.
- Affected behavior: a buyer whose escrow settles may now find the capacity taken and
  need a refund. This is the accepted cost — it affects one deal at a time and has a
  recovery path, against a vector that denies every buyer at once.
- Affected tests: any suite asserting a hold exists after acceptance under default
  configuration. `7091c186c^:domains/vms/storefront/tests/unit/test_two_phase_reserve.py`
  parameterized the TTL and is removed since; what covers the hold path now, the
  likeliest being `domains/vms/storefront/tests/unit/test_capacity_holds.py`, needs
  finding and checking rather than assuming.
- Not affected: the two-phase reserve code, settlement's commit-or-reserve-fresh
  fallback, admission semantics.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md` — the capacity-reservation section, on when
      capacity becomes exclusive in a deal's lifecycle.
- [x] Existing subsystem specification — `openspec/specs/negotiation-protocol/spec.md`.
- [ ] New subsystem specification — none.

### Knowledge to promote

- Unfunded exclusivity is not a shipped default; capacity is held before settlement only
  where holding is compensated — `openspec/specs/negotiation-protocol/spec.md`.
- Why shortening the hold window is not a mitigation — this change's `design.md`.

## Dependencies and Related Changes

- Reversed by `billable-capacity-reservations`, which makes a non-zero default
  defensible by charging for held time. That change should restore a non-zero default as
  part of its own work.
- `negotiation-time-capacity-hold` moves holds *earlier*, the opposite direction, and is
  correctly sequenced behind billing.
- `negotiation-capacity-feasibility-probe` partially offsets this change's cost: a buyer
  learns feasibility during negotiation rather than discovering it after payment, though
  it does not remove the race.
- Independent of `capacity-reservation-lifecycle-hardening`.
