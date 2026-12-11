## ADDED Requirements

### Requirement: Acceptance holds no capacity under shipped configuration

A storefront running its shipped configuration, which is the defaults packaged with it and, where it has a chart, the chart's own values, MUST NOT reserve capacity for a negotiation at acceptance, whether what is accepted is the buyer's opening or a later counter. Under that configuration, capacity MUST become exclusive to a deal only through the reservation made at its settlement, after the selected mechanism's settlement is verified: a compute deal's settlement placement, as `compute-delivery` requires, or the quota the credits service reserves at issuance, as `api-credits` requires. A storefront MAY place a hold at acceptance only where its operator configures a positive acceptance-hold duration and the listing is capacity-backed. A hold placed at acceptance charges its holder nothing, which is why none is configured as shipped ([`adversarial-design.md`, "A move that is cheap to make and costly to suffer is priced, or its abuse is bounded"](../../../docs/guidance/engineering/adversarial-design.md#a-move-that-is-cheap-to-make-and-costly-to-suffer-is-priced-or-its-abuse-is-bounded)). Such a hold MUST lapse at its expiry unless settlement commits it, and settlement MUST NOT depend on one to reserve.

#### Scenario: Terms are accepted and the buyer never settles

- **WHEN** a negotiation's terms are accepted at a storefront running its shipped configuration and the buyer never settles
- **THEN** the site holds no reservation for that negotiation, and another deal may reserve the capacity

#### Scenario: A compute deal settles with no acceptance hold

- **WHEN** a compute deal's settlement is verified and the deal has no acceptance hold
- **THEN** delivery reserves under the deal's settlement placement and commits it for the Agreement's window before anything is dispatched
- **AND** a settlement placement that finds no capacity ends the deal as the seller's failure, with nothing dispatched

#### Scenario: An operator configures an acceptance hold

- **WHEN** a VM storefront whose operator configured a positive acceptance-hold duration accepts terms on a capacity-backed listing
- **THEN** it requests one hold of the agreed capacity under `<negotiation_id>:hold`, and a hold the site grants lapses at its expiry unless settlement commits it
- **AND** on an unbacked listing it requests none
