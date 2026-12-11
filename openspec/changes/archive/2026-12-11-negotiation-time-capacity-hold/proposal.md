## Disposition (2026-12-11)

Archived as folded into another change, without implementation, in a documentation pass, with `--skip-specs`. This change was never designed with the owner, planned or built: it has no branch, review, workflow log or validation record. Below this section is the proposal as written on 2026-08-06 and last amended on 2026-11-26, kept as history. Where it describes the code, this section is the current account.

The change it is folded into is `offer-paid-capacity-holds`, which was named `billable-capacity-reservations` when the text below this section was written. This section and the head notes of `design.md` and `tasks.md` call it the taking change.

**The premise stands.** Two buyers can negotiate the same capacity to completion, and the one who loses learns of it at settlement, after it has funded. A storefront running its shipped configuration reserves nothing at acceptance (`openspec/specs/negotiation-protocol/spec.md`, "Acceptance holds no capacity under shipped configuration"), so a deal's first reservation is its settlement placement, and a placement that finds no capacity ends the deal before delivery, with nothing dispatched (`openspec/specs/compute-delivery/spec.md`, "A deal ended before delivery settles the wait as ended").

**Nothing here was implemented.** No hold is placed before acceptance, nothing releases a hold when a negotiation ends without agreement, and `resize_reservation` has no caller and no route, client method or storefront capacity effect through which a storefront could call it.

**Parts of its plan exist, each delivered by another change or older than this one.**

- *A retried hold placement admits no second reservation.* `unify-compute-delivery-path` (archived 2026-11-07, its decision D6) keyed a reserve by a placement key, `<negotiation_id>:hold` for an acceptance hold, and `redesign-authenticated-requests` (archived 2026-11-30, its decision D32) made the key a required field of every reserve (`openspec/specs/site-capacity/spec.md`, "Reserve replay is keyed by the deal's placement"). This is the "pre-settlement idempotency key" the text below waits for from `capacity-reservation-lifecycle-hardening`, which was archived on 2026-12-11.
- *A negotiation's reservation is recorded.* The storefront's `capacity_holds` table, keyed by negotiation, has recorded an acceptance hold's reservation since the two-phase reserve was built on 2026-06-11, before this proposal was written; its migration step 1 and task 1.2 asked for what was already there.
- *The hold claims the agreed shape.* `negotiation-driven-capacity-resize` (archived 2026-11-11, its decision D11) builds the hold's claim from the agreed terms, not the listing's (`openspec/specs/vm-storefront-fulfillment/spec.md`, "The agreed shape is reserved").
- *A round carries a shape.* The same change let a round after the first revise the capacity shape (`negotiation-protocol`, "A round may revise the capacity shape"), which is what Section 3 below waits for.
- *Settlement adopts a live hold and replaces a lapsed one.* `unify-compute-delivery-path` commits a live acceptance hold under the deal and reserves a settlement placement only where the hold is verified lapsed (`openspec/specs/compute-delivery/spec.md`, "A live acceptance hold is adopted").
- *A hold nobody commits ends without the storefront.* The site lapses a hold at its expiry, on its own clock, and records the end. That is the only thing that ends an accepted hold whose buyer never settles.

**Placement, supersede and release pass to the taking change**, with the questions this proposal answered too early or did not see: what places a hold, and whether a seller may place one a buyer did not ask for; what window a hold claims before acceptance fixes the Agreement's start and horizon; how a held reservation follows a shape change, which needs a route to supersede a reservation, a replay identity for the result, and settlement's adoption of it; what a buyer is told and keeps when a hold is placed or refused; and how release is guaranteed across every way a negotiation ends. Task 3.2a, that a resize admits an `unmanaged` reservation, passes with the supersede question.

**The delta is not merged.** Its two requirements are ADDED to `negotiation-protocol`. "Capacity is held from first commitment, not from agreement" assumes a buyer who inquires and verifies feasibility without proposing, a step that does not exist: a buyer's first request is its opening, which is a proposal. Its MUST is unconditional, so it would bind an unbacked listing, which admits no hold, and bare metal, which places none. And it now sits beside "Acceptance holds no capacity under shipped configuration", which it contradicts for every storefront as shipped. "One reservation spans a negotiation" restates `site-capacity`'s "Reserve replay is keyed by the deal's placement" for a retry and contradicts `compute-delivery`'s "A live acceptance hold is adopted" where it has a held reservation always carried into settlement. Whichever change builds the behaviour writes its own requirements.

**What the text below says that does not hold.**

- "A capacity hold is placed only when a negotiation reaches terms acceptance": under shipped configuration none is placed. Where an operator configures one, the runtime places it on all four acceptance paths: a seller accepting an opening or a counter, a buyer accepting the seller's counter, and an administrator's acceptance.
- "The buyer's first genuine counter-offer" and "a counterparty": rounds are buyer-driven, so the storefront's only counterparty is the buyer, and the seller's counter is its answer within the buyer's request. A buyer's opening is already a signed proposal and may differ from the listing. An exact selection of a time-priced option settled from the Agreement is accepted or refused on the opening, so such a negotiation has no later round.
- "A buyer discovering a listing, asking about it, and verifying feasibility" and "the non-consuming feasibility verification … stays": no buyer step precedes an opening. The only capacity judgement before terms is the seller's listing-source check. Whether a buyer may ask without opening is open in `negotiation-capacity-feasibility-probe`.
- "That section waits on that payload" and "Section 3 … depends on `negotiation-driven-capacity-resize`": it landed on 2026-11-11, and nothing waits.
- "Depends on `capacity-reservation-lifecycle-hardening` for the pre-settlement idempotency key and bounded expiry": the key was delivered as above, and an index on due holds is a performance property this work does not call.
- "Affected code": it omits the site route, client method and storefront capacity effect a supersede needs, the compute delivery path's adoption of a hold, and the API-credit storefront's quota hold at acceptance; the negotiation watchdog takes a repository alone, and has no hook, binding or capacity runtime to release with.
- "Hold population grows from accepted-but-unsettled deals": under shipped configuration there are no holds.
- "Not affected: settlement's commit": settlement adopts a hold by replaying its recorded placement, which a hold placed for another window, or a superseded one, would not answer.
- "Every domain that composes the runtime implements the release hook, as a no-op where it holds nothing": a domain leaves an optional hook unset, as bare metal leaves `place_hold`.

## Why

A capacity hold is placed only when a negotiation reaches terms acceptance
(`decision.action == "accept"`). Until that moment nothing is reserved, so two buyers can
negotiate the same scarce capacity to completion and one discovers at settlement that
there is nothing to give. The failure lands after both parties have committed, which is
the worst place for it.

`negotiation-capacity-feasibility-probe` moves the *detection* earlier without reserving
anything, which is the right first step and deliberately avoids the exclusivity problem.
It does not close the race: a probe answers for an instant and guarantees nothing.

Closing the race means holding capacity while a buyer is still negotiating for it — and
holding capacity is exclusion, which is only acceptable if it is compensated.
`billable-capacity-reservations` makes it compensated. This change is what that enables:
the hold moves from terms acceptance to the buyer's first genuine counter-offer, the
point at which the buyer has demonstrated intent by spending a signed round-trip and is
willing to fund the hold.

Placing it at the buyer's first inquiry was considered and rejected: it would require a
funded commitment before a buyer could ask anything, turning browsing into an on-chain
act.

## What Changes

- Place the capacity hold when a counterparty first makes a genuine counter-offer,
  rather than at terms acceptance.
- Keep inquiry free and unfunded. A buyer discovering a listing, asking about it, and
  verifying feasibility holds nothing, funds nothing, and is charged nothing.
- Carry one reservation through the remainder of a negotiation, superseding it when the
  requested shape changes rather than accumulating a reservation per round.
- Commit the existing hold at settlement, unchanged, so the two-phase reserve the
  current hold already provides is preserved with an earlier first phase.
- Release the hold promptly when a negotiation ends without agreement, rather than
  leaving it to lapse on its funded bound.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `negotiation-protocol`: capacity is held from the counterparty's first genuine
  counter-offer rather than from terms acceptance, one reservation spans a negotiation,
  and inquiry remains unfunded and unheld.

## Non-Goals

- Do not hold capacity at inquiry. Explicitly rejected; inquiry stays free.
- Do not make holds billable — `billable-capacity-reservations` owns that and is a
  prerequisite. Moving holds earlier without billing them is the uncompensated-exclusion
  problem.
- Do not add the round payload that carries a shape change —
  `negotiation-driven-capacity-resize` owns it. This change supersedes the reservation
  when the requested shape changes, and that section waits on that payload.
- Do not change what settlement does with a held reservation; commit is unchanged.
- Do not remove the non-consuming feasibility verification. It stays, and remains the
  only capacity interaction before a counter-offer. What "verifying feasibility" means
  for a buyer is open in `negotiation-capacity-feasibility-probe` (its design, Q2).
- Do not change admission, matching, or scheduling.

## Impact

- Affected code: `kit/negotiation-runtime`'s `NegotiationDomainHooks` and runtime
  (placement called on a differing-terms proposal; a release hook called on terminal
  transitions), `kit/storefront`'s negotiation watchdog (calls the release hook on
  abandonment), the VM storefront's `negotiation_runtime.py` (`_place_capacity_hold`
  and its release counterpart), the negotiation thread's record of its reservation,
  and `resize_reservation`'s first caller.
- Affected behavior: hold population grows from accepted-but-unsettled deals to
  negotiations past their first counter-offer. This is the reason both prerequisites
  exist.
- Affected tests: negotiation unit suites, abandonment paths, and an e2e path proving a
  second buyer cannot reserve capacity another buyer is negotiating for.
- Not affected: settlement's commit, fulfillment, admission semantics.

## Permanent documentation impact

- [x] `docs/development/ARCHITECTURE.md` — the capacity-reservation and negotiation
      sections, on when in a deal's lifecycle capacity becomes held.
- [x] Existing subsystem specification — `openspec/specs/negotiation-protocol/spec.md`.
- [ ] New subsystem specification — none.

### Knowledge to promote

- Capacity is held from the first genuine counter-offer; inquiry is unheld and unfunded
  — `openspec/specs/negotiation-protocol/spec.md`.
- One reservation spans a negotiation and is superseded rather than accumulated — same
  requirement.

## Dependencies and Related Changes

- Depends on `billable-capacity-reservations`: moving holds earlier without billing
  them is the uncompensated-exclusion problem that change exists to prevent, and its
  posted hold rate is what prices a hold at placement, before any terms exist.
- Depends on `capacity-reservation-lifecycle-hardening` for the pre-settlement
  idempotency key and bounded expiry a larger hold population needs.
- Section 3 (supersede on shape change) depends on `negotiation-driven-capacity-resize`,
  which lets a round carry a revised shape and hands `resize_reservation`'s first call
  here. Sections 1, 2, and 4 do not.
- Widens `kit/negotiation-runtime`'s hook contract (placement point, release hook)
  and `kit/storefront`'s watchdog; every domain that composes the runtime implements
  the release hook, as a no-op where it holds nothing.
