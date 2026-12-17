## Why

A buyer must receive usable access for the promised reserved term or receive the entire
rental amount back. Today a compute deal is recorded available when provisioning reports it
active, with nothing checking the buyer's own endpoint, host or key; a prepaid deal pays for
the time provisioning takes; the signed buyer lifecycle read loses the first availability
once service ends (SCM #345); and the full return on non-delivery, the seller's own dispute
filing, is proven only for rate deals against doubles. The marketplace needs one verified
delivery and return contract for VM and bare-metal reservations.

## What Changes

- **Verified delivery.** Before availability, both compute storefronts verify the deal at its
  own authoritative endpoint over SSH — the pinned allocation, the expected host and tenant,
  the exact buyer public key, and that the buyer's instructions are retrievable — never adding
  a seller key or asking for the buyer's private key, and record the first pass as durable,
  immutable evidence before activation and disclosure. A pass shows only what it observed.
- **A signed delivery read.** A separate buyer-scoped read, bound to the negotiation,
  commitment and Agreement digest, returns the first recorded availability (or that none was
  recorded, which is no verdict), the paid term and the verification evidence, with no
  credential; today's strict read is unchanged.
- **A new prepaid timing rule, explicit in the signed terms.** An immediate prepaid
  reservation's paid term starts at verified delivery and runs its full duration; a scheduled
  one keeps its signed start and end, is prepared in a preparation window the site admits,
  and is ready at its start. A start the seller cannot prepare for is refused before any
  approval. Earlier Agreements keep their rule, and legacy offers stay separately identified.
- **One return.** Non-delivery returns everything through the existing self-filing, ruled
  automatically by the dispute authority; no refund happens without that authoritative
  outcome, and an unsupported automatic remedy stays visibly held and blocks offering the new
  rule.
- **Gated.** The new rule ships off and is offered only on current evidence that the site,
  the settlement mapping, the payments service and the dispute authority support it, checked
  in a preflight before each approval.
- Surrender receipts state `delivered` from the retained availability.

## Non-Goals

- Real GPU workload verification, or verification of a buyer's login, which stays deferred as
  an unowned row of the change index.
- Alkahest and API credits.
- A buyer confirmation route; a buyer's observations stay supporting evidence, never a gate or
  a trigger for money or time.
- Switching the new rule on, which follows the external consumers' qualification.
- SCM #346, whose change is already in code; this change records its state and claims no
  closure.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `compute-delivery`: verification before availability and its evidence; the preparation
  window and the immediate envelope with truncation; recovery between evidence, truncation and
  activation.
- `deal-lifecycle`: the versioned delivery term and the Agreement's paid-term mode; the
  deadline under the new rule; the buyer-scoped delivery read; the gate and preflight; the
  ruling as the only return; surrender receipts' `delivered`.
- `negotiation-protocol`: acceptance states the paid-term mode and refuses a start the seller
  cannot prepare for.
- `site-capacity`: a commit's explicit preparation window and activation not before the lease
  start.
- `settlement-servicing`: the new rule's once-part end.

## Dependencies and Related Changes

- None gating. The new rule's qualification depends on external consumers — the published
  payments contract, the payments service and the dispute authority — and on a buyer-side
  consumer's integrated acceptance owned outside this repository (design D19, D20).
- SCM #378 is reproduced first; its fix joins only if it breaks this change's funded-delivery
  boundary, otherwise it keeps a named follow-up (D7).

## Impact

- Code: `domains/compute/delivery`, both compute storefronts, `kit/deal-servicing`,
  `kit/deal-lifecycle-contracts`, `kit/deal-lifecycle`, `kit/deal-lifecycle-client`,
  `kit/deal-lifecycle-buyer`, `kit/arkhai-payments`, `kit/negotiation-runtime`, core's
  `Agreement`, `kit/site`, the registry's lifecycle projection, both compute buyers, and a new
  SSH probe tool.
- Wire: a lifecycle group, an `Agreement` field, a commit field and a new signed read; deployed
  `marketplace-v0.4.0` and `marketplace-v0.5.0` clients refuse only the new option, before
  acceptance.
- Tests: library and application integration in both domains, compatibility matrices under
  both upgrade orders, and both compute lanes on DEV against the doubles.

## New paths

The paths this change creates:

- `tools/ssh-access-probe/`

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

Scoped to the capabilities the change modifies, the change index and the roadmap.

### Knowledge to promote

- D1: the immediate paid term from verified delivery to `compute-delivery`'s spec and
  companion, "The delivery order", and `deal-lifecycle`'s spec, "Non-delivery is established
  at the delivery deadline".
- D2: the scheduled preparation window and start-as-deadline to `compute-delivery`'s spec and
  companion, and the refusal of an unpreparable start to `negotiation-protocol`'s spec.
- D3: the versioned delivery term and `paid_term_start` to `deal-lifecycle`'s spec and
  companion, "Parts and terms", and `negotiation-protocol`'s spec.
- D4: the verification check and what a pass shows to `compute-delivery`'s spec and companion,
  a new "Verifying delivery".
- D5: the buyer-scoped delivery read to `deal-lifecycle`'s spec and companion.
- D6: the ruling as the only return to `deal-lifecycle`'s spec and companion, "External
  authorities".
- D7: #378's outcome to the change index, a named follow-up row where its fix belongs
  elsewhere.
- D8: the rule's scope to `deal-lifecycle`'s spec, beside the delivery term.
- D9: the evidence record to `compute-delivery`'s companion, "Verifying delivery".
- D10: surrender receipts' `delivered` to `deal-lifecycle`'s spec.
- D11: no second return on a new-rule deal to `deal-lifecycle`'s spec and
  `settlement-servicing`'s companion.
- D12: cleanup of the preparation window and envelope to `compute-delivery`'s companion, "The
  end hand-off".
- D13: no destination of its own — it is the existing "A courtesy message carries no weight",
  which `deal-lifecycle`'s companion already applies to a buyer's hints.
- D14: real GPU workload verification to the change index's unowned rows.
- D15: recovery between evidence, truncation and activation to `compute-delivery`'s spec,
  "Every step recovers the same resource".
- D16: existing-rule behaviour to `deal-lifecycle`'s spec, beside the delivery term.
- D17: the gate and preflight to `deal-lifecycle`'s spec and companion, and the operator
  handbook's storefront runbook for turning the rule on.
- D18: the preparation window to `site-capacity`'s spec and companion, "Reservation
  lifecycle".
- D19: the once-part end to `settlement-servicing`'s spec; the external consumers and their
  order to `deal-lifecycle`'s companion, "External authorities", and the roadmap's unowned
  work.
- D20: cross-repository acceptance to `deal-lifecycle`'s companion, "Current limits".
