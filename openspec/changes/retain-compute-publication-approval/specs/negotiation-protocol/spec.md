## MODIFIED Requirements

### Requirement: The seller's reference amount is the selected option's rate

A seller's reference amount for a scalar negotiation MUST be derived from the amount rate of the
option the buyer's proposal selects: the matched accepted escrow for an escrow proposal, or the
settlement option matched by its identity for a settlement selection. A configured negotiation floor
MUST apply only when the selected option advertises no rate. A reference amount MUST NOT be derived
from an option the buyer did not select or from a rate in another asset. The negotiation runtime
MUST give the domain the buyer's pinned proposal when it asks for the reference amount, and a seller
MUST price the pinned proposal in every round, whatever a later counter names. A proposal selecting
nothing the listing offers MUST be priced from no option and no floor, and refused before any seller
decision accepts it.

Where the option an open negotiation selected has changed since its opening only in the numbers of
its rates, the seller MUST continue the negotiation and derive its reference amount from the option
as it stood at the opening. An option of the opening's ID is the same option. Otherwise it
has changed in its numbers alone only where, ID and rate numbers set aside, exactly one
option of the opening listing and exactly one of the current listing have its terms. Where
it has changed otherwise, or the listing offers no such option or more than one, a VM
seller MUST refuse the round before any decision.

#### Scenario: A second mechanism's option is selected on a two-mechanism listing

- **WHEN** a listing offers an Alkahest option and an Arkhai payments option, and the buyer selects
  the payments option
- **THEN** the seller's reference amount is derived from the payments option's rate in its own minor
  units, not from the Alkahest rate

#### Scenario: A listing offering only non-escrow options is negotiated

- **WHEN** a listing offers only Arkhai payments options with rates and the storefront configures a
  negotiation floor
- **THEN** the seller's reference amount is derived from the selected option's rate, and the floor
  is not used

#### Scenario: The selected option is a hidden reserve

- **WHEN** the buyer selects an option that advertises no rate
- **THEN** the seller's reference amount is derived from the configured negotiation floor

#### Scenario: A proposal selects nothing the listing offers

- **WHEN** a buyer's opening names an escrow the listing does not accept, or a selection matching
  no option, and the storefront configures a negotiation floor
- **THEN** the seller derives no reference amount from any option or from the floor, and refuses
  the opening

#### Scenario: A counter names another option

- **WHEN** a buyer's counter names an option other than the one its opening selected
- **THEN** the seller's reference amount, and whether the round bargains an amount, remain the
  opening's

#### Scenario: A counter selects an unpriced option after a priced opening

- **WHEN** a buyer opens on an option with an amount rate and counters selecting an option with
  none, naming an amount of its own
- **THEN** the seller does not accept the counter as an unpriced selection, and any acceptance
  settles the opening's option at an amount bargained against the opening's reference

#### Scenario: A continuation's option was repriced since the opening

- **WHEN** a seller's publication changes only the rate of the option a VM negotiation's opening
  selected, and the buyer continues
- **THEN** the seller decides the round at a reference amount derived from the opening's rate

#### Scenario: A continuation's option is gone or changed beyond its rate

- **WHEN** a seller's publication removes the option a VM negotiation's opening selected, or changes
  its asset, mechanism or lifecycle terms, and the buyer continues
- **THEN** the seller refuses the round, naming `pinned_option_withdrawn`, before any decision

### Requirement: Rate-multiplier negotiation

Where a domain's offering carries a resolvable rate structure, the quantity negotiated
between the parties MUST be a multiplier over the offering's advertised minimum rate
structure rather than an absolute amount for one shape. The multiplier MUST be carried
as an integer in basis points (10,000 is the advertised minimum), and the storefront
MUST record it as the negotiation's negotiated scalar, never under a name that reads
as a price or an amount. The quote for a shape MUST be the selected settlement
option's advertised rate scaled by the ratio of the requested shape's composed price
to the advertised shape's, so the family rates set only that ratio, and then by the
multiplier. Every amount derived from it MUST be computed in exact integer or decimal
arithmetic, rounded upward to the asset's base unit once, and refused rather than
truncated when it exceeds the asset's amount type. A round's concession MUST remain
comparable to the previous round's when the requested capacity shape differs between
them. A seller's commercial floor MUST be expressible once, as a bound on the
multiplier of at most 10,000, and apply to every admissible shape without per-shape
restatement. The quote for a round is derived by each party from the advertised rate
structure and the round's shape and multiplier; it is not carried on the wire.

A buyer reads the rate structure from the registry's listing, authenticated by the
seller's publication. The seller MUST price and pin a negotiation from its most
recent successful registry publication, the rates the buyer read, not from its own
stored listing record. At opening, the seller MUST persist that rate structure and its
digest. Where the published structure has since changed only in the numbers of its
rates, every later round and acceptance MUST be priced at the opening's structure and
carry its digest, a shape revised after the change included. Where it has changed in its
families, or in an entry's asset or unit, a later round or acceptance MUST be refused
with the distinct reason `rate_structure_changed_reopen`; so MUST one of a thread with no
pin or no recorded opening. A republication no registry accepted changes nothing a
negotiation reads. Where the seller's registries last accepted different rate structures,
the seller MUST refuse openings distinctly until they converge, and MUST refuse rounds
and acceptances the same way unless each registry's structure differs from the opening's
in the numbers of its rates alone. A shape-priced listing no registry has accepted a
publication of MUST take no opening. A registry holding a publication record of a
shape-priced listing but no retained accepted payload counts as holding a different rate
structure, and not one differing in numbers alone, while another registry's is known. The
buyer may still exit the negotiation.

A buyer MUST refuse an acceptance whose derived payment exceeds its own monetary
ceiling ([`adversarial-design.md`, "A claim is admitted on the first footing that applies"](../../../../../docs/guidance/engineering/adversarial-design.md#a-claim-is-admitted-on-the-first-footing-that-applies)). A price the buyer derives rather than states MUST price the shape it opens
with, not the listing's advertised shape. Settlement MUST read money only from the
Agreement and its bound mandate, never from the negotiated scalar.

#### Scenario: Family rates change without changing the advertised total

- **WHEN** the numbers of family rates change after opening so the listing's own total is
  unchanged but a revised shape would have a different price, and the buyer revises the
  shape
- **THEN** the round is priced at the opening's family rates, and the reply carries the
  opening's digest

#### Scenario: A rate structure changes beyond its numbers

- **WHEN** a family is added to or removed from a listing's published rate structure, or an
  entry's asset or unit changes, after a negotiation opened
- **THEN** a continuation or acceptance is refused as `rate_structure_changed_reopen`
  and the buyer must reopen against the new listing

#### Scenario: Requested shape changes between rounds

- **WHEN** a counterparty changes the requested capacity shape between two rounds
- **THEN** the negotiated multiplier remains the axis of comparison, and prior
  concessions are not discarded or re-anchored because the shape changed

#### Scenario: Seller floor applies to an unanticipated shape

- **WHEN** a shape the seller never explicitly priced is requested
- **THEN** the seller's multiplier floor applies to it without a per-shape floor being
  configured

#### Scenario: Agreed terms are recorded

- **WHEN** a negotiation concludes successfully
- **THEN** the recorded terms determine one price, derivable from the agreed multiplier,
  the agreed shape, and the advertised rate structure

#### Scenario: A quote exceeds the asset's amount type

- **WHEN** evaluating a shape at a multiplier would produce an amount the settlement
  asset cannot represent
- **THEN** the round is refused with that reason and no truncated amount is proposed

#### Scenario: A smaller shape is quoted by the composed-price ratio

- **WHEN** a selected option advertises a rate for the listing's shape and the
  requested shape's composed price is half the advertised shape's
- **THEN** the quote at 10,000 basis points is half what the option's rate charges for
  the same duration, rounded upward once

#### Scenario: A seller configures a floor above the advertised rates

- **WHEN** a seller configures a multiplier floor above 10,000
- **THEN** the storefront refuses the configuration at load

#### Scenario: A republication fails during a negotiation

- **WHEN** a seller's republication of a listing fails at every registry after a
  negotiation opened
- **THEN** the negotiation continues against the rates last published successfully

#### Scenario: Registries hold different rates

- **WHEN** one of a seller's registries accepted a republication whose rates differ in
  number alone and another refused it
- **THEN** the seller refuses openings on the listing with a distinct reason until its
  resend brings the registries to the same rates, and an open negotiation continues at the
  rates it opened on

#### Scenario: Registries hold different structures

- **WHEN** one of a seller's registries accepted a republication that adds a family rate and
  another refused it
- **THEN** the seller refuses openings, rounds and acceptances on the listing with that
  distinct reason until the registries converge

#### Scenario: A registry's accepted rates are unknown

- **WHEN** after an upgrade from a release that kept no published payload, one of a
  seller's registries accepts a republication of a shape-priced listing and another
  that held the listing refuses it
- **THEN** the seller refuses openings, rounds and acceptances on the listing with
  the divergence reason until the other registry accepts a publication

#### Scenario: A buyer's acceptance would exceed its ceiling

- **WHEN** the payment derived from a seller's offer — its multiplier, the agreed
  shape and duration, and the published rates — exceeds the buyer's monetary ceiling
- **THEN** the buyer refuses to accept it

#### Scenario: A buyer opening with a smaller shape derives its prices for that shape

- **WHEN** a buyer opens with a shape smaller than the listing's and states no price
- **THEN** its derived opening and ceiling prices are the selected option's rate
  scaled by the opening shape's composed-price ratio and rounded up to a whole base
  unit, so it opens at the advertised minimum for what it asks, not above it by the
  inverse of that ratio

#### Scenario: The negotiated scalar is not money

- **WHEN** a shape-priced negotiation is accepted
- **THEN** the storefront records the agreed multiplier as the negotiation's negotiated
  scalar, and the Agreement, its mandate, and settlement carry the derived payment
