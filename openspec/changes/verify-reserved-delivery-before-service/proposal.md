## Why

A buyer must receive usable access for the promised reserved term or receive the entire
rental amount back. Today a compute deal is recorded available when provisioning reports it
active, with nothing checking the buyer's own endpoint, host or key; nothing pins a VM guest's
identity; a prepaid deal pays for the time provisioning takes; a scheduled deal has no way to
be ready at its start without giving access early; the signed buyer lifecycle read loses the
first availability once service ends (SCM #345); and the full return on non-delivery, the
seller's own dispute filing, is proven only for rate deals against doubles. The marketplace
needs one verified delivery and return contract for VM and bare-metal reservations.

## What Changes

- **Verified delivery.** Both compute storefronts verify a deal at its own authoritative
  endpoint over SSH — the pinned allocation, the host by a pinned host key, the tenant, the
  exact buyer public key, and that the buyer's instructions are retrievable — never adding a
  seller key, asking for the buyer's private key or disclosing anything, and record each pass
  as durable, immutable evidence. A pass shows only what it observed. On existing-rule deals
  the check is a diagnostic after availability that changes nothing.
- **A pinned endpoint identity.** Provisioning serves a separate versioned record binding each
  buyer-facing endpoint to its host keys: a VM guest's generated on the execution host at
  create, a bare-metal host's from its connection's pin.
- **A signed delivery read.** A separate buyer-scoped read, bound to the negotiation,
  commitment and Agreement digest, returns the first recorded availability (or that none was
  recorded, which is no verdict), the paid term and the evidence, with no credential; today's
  strict read is unchanged.
- **A new prepaid timing rule, explicit in the signed terms.** An immediate prepaid
  reservation's paid term starts at durable usable access and runs its full duration. A
  scheduled one keeps its signed window exactly: it is armed inside a preparation window the
  site admits at reserve, and its access opens at the signed start by the storefront's own
  decision on its clock — the host asking the storefront — with no access before it, no grace
  and no extension; an opening probe at the start establishes delivery. A start the seller
  cannot prepare for is refused before any approval. Earlier Agreements keep their rule, and
  legacy offers stay separately identified.
- **One full return.** Non-delivery, and any early end the seller causes even after use, is
  returned in full through the existing self-filing, ruled automatically by the dispute
  authority; a buyer's own filing, when the seller never files, is ruled by the authority's
  operator, never paid on the buyer's assertion alone; no refund happens without that
  authoritative outcome, and the claim is unchanged.
- **Gated.** The new rule ships off and is offered only on authority-signed support statements
  valid through the approval deadline, checked at acceptance, rechecked by the buyer
  immediately before approval, and enforced by Payments refusing an unsupported approval.
- Surrender receipts state `delivered` from the retained availability; #378's settlement
  correction joins the funded-delivery work.

## Non-Goals

- Real GPU workload verification, or verification of a buyer's login, which stays deferred as
  an unowned row of the change index.
- Alkahest and API credits; rate (on-demand and spot) deals.
- A buyer confirmation route; a buyer's observations stay supporting evidence, never a gate or
  a trigger for money or time.
- Switching the new rule on, which follows the external consumers' qualification; scheduled
  deals stay refused in each domain until its host connection qualifies on a real DEV host.
- Reconciling #378's historical live operation, and SCM #346, whose change is already in code;
  this change records their state and claims no closure.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `compute-delivery`: verification and its evidence; the existing-rule diagnostic; the
  immediate term from durable usable access; scheduled arming, opening and reconciliation;
  the window, waiting, activation, availability and credential requirements those change;
  recovery.
- `deal-lifecycle`: the versioned delivery term and the Agreement's paid-term mode; the
  option's vocabulary; the deadline under the new rule; the full return on non-delivery and
  on a seller's early end; the gate and its signed statements; the buyer-scoped delivery read;
  surrender receipts' `delivered`; the dispute window's bound on a paid-term option.
- `negotiation-protocol`: acceptance states the paid-term mode and refuses a start the seller
  cannot prepare for, counted from the approval expiry.
- `site-capacity`: a reserve's preparation start in admission, replay and overlap; the first
  commit within the reserved window; a prepared lease's activation and deadline.
- `settlement-servicing`: the new rule's once-part end, and the mandate timing and derivation
  requirements it modifies.
- `compute-provisioning-contract`: the endpoint-identity record, with a gated fulfillment's
  gate key; the signed status read's support field; the lease view's preparation start.
- `physical-provisioning`: a VM guest's host key generated at create; bare metal's pin copied
  at grant; the scheduled access gate's install, its host-generated gate key, and the request
  forms an older service refuses.

## Dependencies and Related Changes

- None gating. The new rule's qualification depends on external consumers — the published
  payments contract, the payments service and the dispute authority — and on a buyer-side
  consumer's integrated acceptance owned outside this repository (design D19, D20).
- Open pull requests overlap the work — a provisioning callback-retry fix (#426), a
  once-accounting draft (#387) and a capacity probe (#335); their owners' contracts are kept
  and the work is coordinated before shared code is edited (design, "Implementation cadence").

## Impact

- Code: `domains/compute/delivery`, both compute storefronts, `kit/deal-servicing`,
  `kit/deal-lifecycle-contracts`, `kit/deal-lifecycle`, the compute storefront clients,
  `kit/deal-lifecycle-buyer`, `kit/arkhai-payments`, `kit/arkhai-mediation`,
  `kit/negotiation-runtime`, core's `Agreement`, `kit/site`, the compute provisioning
  contracts, service and both domains' codecs and Ansible roles, the registry's lifecycle
  projection, both compute buyers, and a new SSH probe tool.
- Wire: a lifecycle group, an `Agreement` field, a reserve field, a new signed read, a
  provisioning read, a support field in provisioning's signed status read, a storefront gate
  route answering questions signed with a host-generated gate key, a gated VM requirements field and
  bare-metal materialization kind that older provisioning services refuse, and two external
  support statements; deployed
  `marketplace-v0.4.0` and `marketplace-v0.5.0` clients refuse the new option before
  acceptance, and, until upgraded, cannot acknowledge a surrender made before availability on
  a deal with a dispute authority, so buyers upgrade before sellers (design D10); deployed sites and storefronts are fenced as D18 and D25 state.
- Tests: library and application integration in both domains, compatibility matrices under
  both upgrade orders, and both compute lanes on DEV against the doubles.

## New paths

The paths this change creates:

- `tools/ssh-access-probe/`
- `openspec/specs/compute-delivery/configuration.md`

## Permanent documentation impact

- [ ] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

Scoped to the capabilities the change modifies, the change index and the roadmap.

### Knowledge to promote

- D1: the immediate paid term from durable usable access to `compute-delivery`'s spec and
  companion, "The delivery order", and `deal-lifecycle`'s spec, "Non-delivery is established
  at the delivery deadline".
- D2: scheduled arming, opening and reconciliation to `compute-delivery`'s spec and
  companion, and the clock bound `b` and the per-domain hold `scheduled_activation_enabled`
  to a new `compute-delivery` `configuration.md`; the owner's principle that a scheduled deal
  opens on the deciding authority's clock, with no access before its start, no grace, and a full return on a missed opening, to
  `compute-delivery`'s companion.
- D3: the versioned delivery term and `paid_term_start` to `deal-lifecycle`'s spec and
  companion, "Parts and terms", and `negotiation-protocol`'s spec.
- D4: the verification check and what a pass shows to `compute-delivery`'s spec and companion,
  a new "Verifying delivery".
- D5: the buyer-scoped delivery read to `deal-lifecycle`'s spec and companion.
- D6: the full return on non-delivery and on a seller's early end — the owner's principle
  that a paid-term reservation the seller ends early is refunded in full even after use — to
  `deal-lifecycle`'s spec and companion, "External authorities".
- D7: #378's correction to `settlement-servicing`'s spec where its signed-duration
  reproduction states behaviour, and its state to the change index.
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
- D15: recovery to `compute-delivery`'s spec, "Every step recovers the same resource".
- D16: existing-rule behaviour and the diagnostic to `deal-lifecycle`'s spec, beside the
  delivery term, and `compute-delivery`'s spec.
- D17: the gate, the signed statements and the recheck to `deal-lifecycle`'s spec and
  companion; the switch, the selected payments revision and the pinned signer identities to
  `settlement-configuration`'s `configuration.md`, beside "Dispute authority preferences";
  turning the rule on, enabling a domain's scheduled activation after its real-host
  qualification, and the drain before a downgrade, to a new operator handbook section,
  "Turning the paid-term rule on and off"; provisioning's status support field to
  `compute-provisioning-contract`'s spec.
- D18: reserve-time admission of the occupied interval to `site-capacity`'s spec and
  companion, "Reservation lifecycle".
- D19: the once-part end to `settlement-servicing`'s spec; the external consumers and their
  order to `deal-lifecycle`'s companion, "External authorities", and the roadmap's unowned
  work.
- D20: cross-repository acceptance to `deal-lifecycle`'s companion, "Current limits".
- D21: the earliest scheduled start to `negotiation-protocol`'s spec.
- D22: the retrieval check to `compute-delivery`'s spec, beside "Credentials are disclosed
  only through a live, admitted read".
- D23: the immediate commit's deadline to `compute-delivery`'s and `site-capacity`'s specs.
- D24: the storefront-decided gate to `compute-delivery`'s spec and companion and
  `physical-provisioning`'s spec, and the storefront origin the gate's hosts reach to
  `compute-delivery`'s `configuration.md`; its general rule, "An access fence opens on the deciding
  authority's clock", proposed to the engineering guidance's `adversarial-design.md` through
  its intake.
- D25: the endpoint-identity record to `compute-provisioning-contract`'s spec, and its sources
  to `physical-provisioning`'s spec and companion.
- D26: the unchanged claim ruled as a full return to `deal-lifecycle`'s companion, "External
  authorities".
