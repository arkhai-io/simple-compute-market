# Negotiation Protocol Specification

## Purpose

Define the buyer-driven signed round protocol, deterministic terms derivation, policy hooks, and persisted negotiation state.

## Requirements

### Requirement: Acceptance persists opaque settlement data

Seller acceptance MUST return exact `agreement_bytes` and any mechanism-owned `settlement_data` in the negotiation response and `NegotiationOutcome`. The runtime MUST persist them together in `negotiation_threads` at the acceptance chokepoint. Core MUST carry settlement data opaquely; domain settlement MUST load the accepted mandate by negotiation ID rather than rebuild it from history or current configuration.

#### Scenario: Payment acceptance is resumed

- **WHEN** a buyer or seller resumes an accepted `arkhai.payments.v1` negotiation
- **THEN** it uses the same Agreement bytes and seller-derived mandate stored in `settlement_data`

### Requirement: Buyer-driven synchronous rounds
Negotiation MUST use signed HTTP request/response rounds initiated by the buyer; the seller MUST return its next message inline and MUST NOT require a symmetric push channel.

#### Scenario: Buyer continues a negotiation
- **WHEN** the buyer submits the signed current history to the seller
- **THEN** the seller verifies it, persists the round, and returns the next decision synchronously

### Requirement: Deterministic agreed terms

On acceptance, negotiation MUST produce exactly one Agreement containing `negotiation_id`, `listing_id`, `listing_hash`, canonical `buyer` and `seller` principals, the exact selected settlement option, opaque buyer `settlement_params`, `amount`, `asset`, `duration_seconds`, explicit `start_utc`, domain-owned `provision_terms`, and `accepted_at`. The seller MUST resolve relative start requests at acceptance. Both parties MUST retain the exact returned Agreement bytes, not reconstruct them. Each mechanism defines its own commitment hash.

#### Scenario: Seller accepts a proposal

- **WHEN** a round terminates in acceptance
- **THEN** its Agreement pins the exact option's optional `price`, required `settlement` and optional `lifecycle`, and an explicit start time

#### Scenario: Both participants retain the accepted Agreement

- **WHEN** the buyer receives the accept response
- **THEN** buyer and seller retain the exact Agreement bytes and neither reserializes a replacement before settlement

### Requirement: Injectable policy decision
The protocol engine MUST delegate schema-specific per-turn decisions to an injected round policy while retaining transport, authentication, history persistence, stage events, and terminal-state handling in the role shell.

#### Scenario: Policy passes control
- **WHEN** a negotiation middleware returns no decision
- **THEN** the next middleware receives the context; the first returned decision terminates the chain

### Requirement: Protocol state persistence
The seller MUST persist negotiation threads, messages, terminal state, and agreed terms needed to authenticate continuation and inspect negotiation outcomes.

#### Scenario: Buyer continues an existing thread
- **WHEN** a buyer submits a continuation for a persisted nonterminal negotiation
- **THEN** the seller loads the stored thread, appends the next protocol-visible messages, and updates terminal/agreed state as appropriate

### Requirement: Versioned domain provision envelope
Shared buyer and storefront clients MUST carry provision intent in a versioned domain envelope containing domain kind and domain-defined payload, without compute-specific parameters in the shared wire.

#### Scenario: VM buyer opens negotiation
- **WHEN** a VM buyer constructs initial provision intent
- **THEN** the shared client transmits the VM domain kind and VM-owned payload through the generic envelope

#### Scenario: API-credit buyer opens negotiation
- **WHEN** an API-credit buyer constructs initial provision intent
- **THEN** the same shared client transmits the API-credit domain kind and API-credit-owned payload without VM fields

#### Scenario: Envelope kind does not match storefront domain
- **WHEN** a storefront receives provision terms for a different domain kind or unsupported payload version
- **THEN** it rejects the round before policy or settlement processing with an actionable compatibility error

### Requirement: Obsolete provision wire rejection
The shared client and storefront MUST reject the obsolete flat compute-shaped provision-terms form rather than silently coercing it.

#### Scenario: Flat provision request is submitted
- **WHEN** a client submits flat provision fields without a supported domain envelope
- **THEN** the storefront returns a version/shape error and does not begin or continue negotiation

### Requirement: Additive settlement option carriers

Listings MAY carry ordered `SettlementOption` envelopes. Acceptance MUST pin one exact option through `SettlementSelection`, containing its `option_id`, a `settlement` envelope with the same `schema` and buyer-owned parameters, and optional `expiration_unix`. Buyer parameters MUST remain opaque and enter Agreement `settlement_params` without the schema tag; they MUST NOT replace seller-owned parameters. Alkahest-only acceptance MAY omit a selection. Absent optional price and lifecycle keys MUST be omitted.

#### Scenario: Legacy Alkahest negotiation is serialized

- **WHEN** an Alkahest-only listing has no settlement options or selection
- **THEN** negotiation does not synthesize a shared option from its escrow fields

#### Scenario: Arkhai payment option is advertised

- **WHEN** a listing supports `arkhai.payments.v1`
- **THEN** its option is carried in `settlement_options` without rewriting Alkahest escrow fields

### Requirement: Deterministic option identity

A settlement option ID MUST be lowercase SHA-256 of sorted compact UTF-8 JSON of `settlement` and any present `price` and `lifecycle`. Rates MUST serialize their values as decimal strings. Seller acceptance MUST exact-match the stored listing option and derive mechanism values from it, not buyer-supplied duplicates. An unrecognized option shape MUST be refused at selection before approval or funding.

#### Scenario: Buyer changes condition after discovery

- **WHEN** a buyer changes option parameters so the ID or body no longer matches the stored option
- **THEN** acceptance fails without creating an Agreement

#### Scenario: Lifecycle rights change

- **WHEN** only an option's lifecycle terms change
- **THEN** its option ID changes; an absent lifecycle is hashed without that key

### Requirement: Uint256-safe negotiation values

Negotiated scalar payment amounts in proposals, rates, accepted obligations, and persisted agreed state MUST remain non-negative integers without precision loss. A seller's reference amount derived from an option's rate or from its configured negotiation floor MUST be computed with integer arithmetic on exact values, never through binary floating point or a fixed-precision decimal context; truncation to whole base units is the only permitted rounding. Canonical JSON wire representations MUST encode uint256-domain values as decimal-digit strings, and persistence MUST round-trip values larger than JSON's safe-integer range and SQLite's signed 64-bit range without rounding or truncation.

#### Scenario: Negotiation uses an 18-decimal token amount

- **WHEN** a proposal contains an amount greater than SQLite's signed 64-bit maximum as a decimal-digit wire value
- **THEN** the seller authenticates and evaluates that exact integer, persists it losslessly, and returns accepted or counterproposal artifacts with the same precision

#### Scenario: Proposal amount is not an unsigned decimal integer

- **WHEN** an amount is negative, fractional, boolean, or otherwise not a non-negative decimal integer
- **THEN** the negotiation rejects it instead of rounding, truncating, or interpreting it through a floating-point value

#### Scenario: A long-duration reference amount exceeds a fixed-precision context

- **WHEN** the selected option advertises a base-unit rate with 21 significant digits and a buyer
  requests a one-year duration
- **THEN** the seller's reference amount equals the rate multiplied by the duration in seconds,
  divided by 3600 and truncated to whole base units, exactly

#### Scenario: The negotiation floor is configured as decimal text

- **WHEN** the selected option advertises no rate and the storefront's negotiation floor is configured
- **THEN** the floor is parsed exactly from its decimal text and never through a floating-point value

### Requirement: Principal-bound negotiation history

Every negotiation MUST persist durable ownership by the exact canonical scheme-tagged buyer and seller principals established at opening. Every protocol-visible message MUST preserve its authenticated author's complete principal and role. Each state-changing buyer or administrator request MUST use the shared version 2 body-bound request contract, and seller responses MUST authenticate the seller principal. Accepted Agreements MUST preserve the exact buyer and seller parties from the canonical thread. Address claims in bodies, identifier-only comparisons, provider identifiers, and unsigned query values MUST NOT establish identity, authorship, or ownership.

#### Scenario: Buyer changes its principal mid-thread

- **WHEN** a continuation request is validly signed by a principal other than the thread's authorized buyer and no completed rotation binds it
- **THEN** the seller rejects the round without changing message history, terminal state, or Agreement

#### Scenario: Signed negotiation body is changed

- **WHEN** any identity-bearing or decision-bearing field differs from the body covered by the request proof
- **THEN** the seller rejects the request before policy evaluation or negotiation state mutation

#### Scenario: Administrator advances a negotiation

- **WHEN** an authenticated administrator advances or force-accepts an existing thread
- **THEN** the resulting message records that administrator's exact principal with the administrator role while the thread and any accepted Agreement retain their original buyer and seller principals

#### Scenario: Ed25519 parties agree payment terms

- **WHEN** Ed25519 buyer and seller principals complete deterministic rounds selecting `arkhai.payments.v1`
- **THEN** the Agreement preserves both exact party principals and the settlement selection without requiring EVM addresses

### Requirement: Negotiation inherits an immutable listing-domain binding

Opening a negotiation MUST transactionally load the authoritative seller listing and common binding, resolve the exact pre-registered contract, validate the versioned provision envelope with that contract, and persist the thread, canonical parties, opening message, initial domain artifact, trusted site, offering mode, domain identity, and contract version before policy runs. Caller-supplied discriminators are assertions only. Continuation, Terms reduction, and acceptance MUST route from the recorded thread binding.

#### Scenario: Opening matches the VM listing

- **WHEN** a buyer opens a supported VM provision envelope against a VM-bound listing
- **THEN** the new thread copies that exact binding and only the selected VM policy receives the normalized message

#### Scenario: Opening names another domain

- **WHEN** a valid bare-metal envelope is submitted against a VM-bound listing, or any requested mode/domain/version conflicts
- **THEN** the storefront rejects the opening before message persistence, policy, capacity, settlement, or fulfillment effects

#### Scenario: Configuration changes during an accepted thread

- **WHEN** the current registration or listing changes after a thread recorded an exact nonterminal or accepted binding
- **THEN** recovery resolves the recorded contract or blocks that record and never redirects it to the new mapping

### Requirement: Scalar negotiation participation is a mechanism declaration

A settlement mechanism's registration MUST declare whether it negotiates a scalar
amount. For a scalar-declaring mechanism, the existing strict behavior applies,
including rejection of a proposal missing the amount. For a mechanism that declines
the scalar, negotiation MUST proceed take-it-or-leave-it over the published option,
the missing-amount rejection MUST NOT apply, and buyer ordering MUST treat its
listings as priceless.

A seller's default negotiation policy MUST accept an exact selection of an
advertised option that bargains no amount once the selection and the inventory
behind it have passed the seller's guards, and no scalar bargaining policy MAY
counter such a selection: a policy that waits for an amount the option never
carries would counter it forever. A buyer MUST accept a seller acceptance that
carries no amount for such an option, and MUST refuse one that omits the amount for
an option bargained through an `amount` rate; a rate on any other field does not
make an option bargain an amount.

A selection carries no shape of its own: whether a buyer's opening bargains an
amount MUST be read from the advertised option it selects, as the seller's policies
read it, so an opening that selects an option bargained through an `amount` rate
MUST carry the amount. When the seller materializes a selection into a concrete
mechanism plan, the buyer MUST check that plan against the selected option's entry
before accepting it, rather than requiring the plan to repeat the option's
parameters.

#### Scenario: A buyer selects a priced option

- **WHEN** a buyer opens a fresh negotiation with a selection of an advertised option
  bargained through an `amount` rate
- **THEN** the opening carries the amount, and the seller does not refuse it for a
  missing amount

#### Scenario: The seller materializes a selected Alkahest option

- **WHEN** a seller accepts a selection of an Alkahest option with a concrete escrow
  plan
- **THEN** the buyer accepts the plan only if its chain, escrow contract, token and
  arbiter match the selected entry

#### Scenario: A non-scalar mechanism reaches acceptance

- **WHEN** a buyer opens negotiation with a settlement selection for a mechanism that
  declares no scalar and no `fields.amount`
- **THEN** the round is not rejected for a missing amount and the negotiation can
  reach acceptance on the published option's terms

#### Scenario: The default policy accepts an unpriced selection

- **WHEN** a buyer opens negotiation with an exact selection of an advertised option
  that bargains no amount, under the seller's default policy
- **THEN** the seller accepts on the published option's terms rather than countering

#### Scenario: The buyer distinguishes an amount rate from other rates

- **WHEN** a seller accepts with no amount a selected option whose only rate is on a
  field other than `amount`
- **THEN** the buyer accepts the agreement
- **AND** an amountless acceptance of an option with an `amount` rate is refused

#### Scenario: A scalar mechanism keeps the guard

- **WHEN** a buyer opens negotiation under a scalar-declaring mechanism without an
  amount
- **THEN** the proposal is rejected exactly as today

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

- **WHEN** a seller's publication reprices the option a VM negotiation's opening selected, and
  the buyer continues
- **THEN** the seller refuses the round, naming `pinned_option_withdrawn`, before any decision

### Requirement: An Alkahest obligation uses exactly the release condition its listing authorizes

Every published Alkahest settlement option MUST carry an authorized release condition — an
arbiter and its demand data — for the chain it publishes on. Where a buyer's proposal selects a
release condition, the seller MUST reject the round unless the selected arbiter and demand data
equal a condition the listing authorizes for that chain, including when the listing authorizes
none. Independently of any seller policy, the plan a seller materializes MUST use exactly the
authorized condition the proposal selected, or the listing's authorized condition where the
proposal selected none, and a listing whose authorized condition is missing or cannot be read
MUST fail closed before any obligation is accepted. A seller MUST NOT accept an Alkahest deal
without its materialized plan: a plan that cannot be materialized refuses the acceptance, and an
exact settlement selection of a mechanism whose deals need a plan is accepted only with that
plan; only a mechanism that settles from the Agreement alone is accepted without one. An escrow
proposal MUST name the escrow contract it funds: a proposal naming none, or the zero address,
MUST be refused, by the seller's escrow-shape policy, which every domain runs ahead of its
configured policies, and, independently of any seller policy, by plan materialization, while a
negotiation that carries no escrow proposal is unaffected. An escrow proposal naming a contract the listing does not accept, including against a
listing accepting none, or a literal field such as its token other than that accepted entry's,
MUST be refused before any seller decision accepts it, by the seller's escrow-shape policy, which
every domain runs ahead of its configured policies, and, independently of any seller policy, by
the seller's acceptance, through which every plan a seller materializes passes; no listing
entry prices such a proposal.

#### Scenario: A proposal substitutes the recipient

- **WHEN** a buyer proposes an Alkahest escrow naming the listing's advertised arbiter with a
  recipient other than the one its demand data authorizes
- **THEN** the seller rejects the round and no plan is materialized

#### Scenario: A listing authorizes no release condition

- **WHEN** a buyer proposes an Alkahest escrow naming a release condition against a listing that
  authorizes none
- **THEN** the seller rejects the round rather than accepting the buyer's condition

#### Scenario: A proposal names no escrow address

- **WHEN** a buyer's Alkahest proposal names no escrow address, or the zero address
- **THEN** the seller refuses it, naming the unpinned contract, and no plan is materialized
  and no listing entry prices it

#### Scenario: A proposal names an escrow the listing does not accept

- **WHEN** a buyer's Alkahest proposal names an escrow contract the listing does not accept, or
  any escrow against a listing accepting none
- **THEN** the seller refuses it, naming `escrow_not_in_accepted_set`, and no listing entry
  prices it

#### Scenario: A proposal names the listing's escrow in another token

- **WHEN** a buyer's Alkahest proposal names an escrow contract the listing accepts with a token
  other than the one that entry fixes, whatever policies the seller configures
- **THEN** the seller refuses it, naming `escrow_field_mismatch`, and no plan is materialized

#### Scenario: A policy accepts an unpinned proposal

- **WHEN** a seller's policies would accept a buyer's Alkahest proposal that names no escrow
  address
- **THEN** plan materialization refuses it and no obligation is accepted

#### Scenario: The seller configures no escrow-shape policy

- **WHEN** a seller's configured policies would accept a buyer's proposal selecting an
  unauthorized release condition, whatever guard runs ahead of them
- **THEN** plan materialization refuses it and no obligation is accepted

#### Scenario: The plan cannot be materialized

- **WHEN** a seller accepts an Alkahest proposal whose release condition is authorized but whose
  plan cannot be materialized, for a reason other than the release condition
- **THEN** the seller refuses the acceptance and records neither an Agreement nor a plan

#### Scenario: An exact selection names a mechanism that needs a plan

- **WHEN** a buyer's opening selects an advertised option exactly, and the seller has no way to
  build that mechanism's plan from the selection
- **THEN** the seller refuses the opening rather than accepting a deal it cannot settle

### Requirement: The accept reply carries no escrow terms

A seller's accept reply MUST NOT carry materialized escrow terms beside its settlement
plan, and a buyer MUST NOT read escrow terms from a reply. The settlement plan a reply
carries is the seller's committed copy of what the Agreement and its listing determine,
which the buyer compares with its own derivation and never funds in its place.

#### Scenario: A seller accepts an Alkahest proposal

- **WHEN** a VM, bare-metal, or API-credit seller accepts an Alkahest escrow proposal
- **THEN** its reply carries the Agreement and the settlement plan, and no
  `accepted_escrow_terms`

#### Scenario: A reply carries escrow terms

- **WHEN** a buyer receives an accept reply that carries `accepted_escrow_terms`
- **THEN** the buyer ignores them and funds only the escrow it derives

### Requirement: The protocol ends at the mechanism's commitment act

The negotiation protocol MUST consist of discovery, negotiation, and the selected mechanism's commitment act. Every later exchange MUST be post-commitment lifecycle, governed by the `deal-lifecycle` capability and visible to arbitration only through evidence. Core MUST keep the agreement and commitment carriers schema-opaque.

#### Scenario: A buyer commits and never reports it

- **WHEN** a buyer approves a hosted mandate and sends nothing to the seller
- **THEN** the deal is committed but unstarted, and the buyer has broken no protocol step

### Requirement: Each option names its dispute authority

A clause MUST be decided by the dispute authority its option names, an independent party identified per deal by its interface and that interface's fields. A buyer MUST refuse an option whose authority it has not accepted, whose interface its client has no adapter for, or that does not advertise the option's payment mechanism. A dispute authority MUST be chosen by choosing among options; a buyer MUST NOT edit seller-owned option parameters.

#### Scenario: A seller offers two dispute authorities

- **WHEN** a listing carries two otherwise equal options whose clauses name different dispute authorities
- **THEN** the buyer chooses its dispute authority by selecting one option, and each has its own option ID

### Requirement: An exact selection of a time-priced option settled from the Agreement is accepted only at its total

When a seller accepts an exact settlement selection of an option whose mechanism builds no
obligation and settles from the Agreement alone, the Agreement's amount is the whole payment.
Where the selected option has one `amount` rate that scales by time, identified by its field and
not by its position among the option's rates, the seller MUST accept the selection only at that
rate over the requested duration, truncated to whole base units: the same total the seller's
reference amount names. A selection carrying another amount, a total that truncates to zero, and
an option advertising more than one `amount` rate MUST be refused before any negotiation thread,
Agreement, or settlement data is kept. A selection carrying no amount MUST be accepted at that
total. Options without a time-scaled `amount` rate, and mechanisms that build an obligation, are
unaffected.

#### Scenario: A buyer proposes half the total

- **WHEN** a buyer selects an option charging 1000000 base units an hour for 1800 seconds and
  proposes 250000
- **THEN** the seller refuses the selection and keeps no thread, Agreement, or settlement data

#### Scenario: A buyer proposes no amount

- **WHEN** a buyer selects the same option for 1801 seconds and proposes no amount
- **THEN** the seller accepts at 500277 base units, and the Agreement and its settlement data
  carry that amount

#### Scenario: The duration is priced at zero

- **WHEN** a buyer selects an option charging 1 base unit an hour for 60 seconds
- **THEN** the seller refuses the selection, whatever amount it carries, and keeps nothing

### Requirement: Negotiation recovery is deterministic

Recovery of a persisted thread MUST use its recorded buyer and seller principals and MUST authorize a continuation only for the recorded buyer or a replacement principal bound by a completed rotation.

#### Scenario: A nonterminal thread is recovered

- **WHEN** the seller restarts with a nonterminal negotiation persisted and the thread's recorded buyer resumes it
- **THEN** the seller continues the same thread and canonical history without replaying prior policy decisions or changing accepted party ownership

### Requirement: Seller feasibility precedes pricing

Before pricing a requested capacity shape, a seller policy MUST evaluate that shape
against every dimension it constrains, quantitatively as well as categorically. A
policy MUST NOT price a shape it has already determined it will not serve.

#### Scenario: Requested shape exceeds a quantitative constraint

- **WHEN** a requested shape exceeds a seller constraint on a quantitative dimension
- **THEN** the seller declines on that basis rather than quoting a price for it

#### Scenario: Requested shape fails a categorical constraint

- **WHEN** a requested shape names a categorical attribute the seller does not offer
- **THEN** the seller declines without pricing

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
stored listing record. At opening, the seller MUST persist the digest of that rate
structure. A later round or acceptance MUST be refused with the distinct reason
`rate_structure_changed_reopen` if the published structure changed, even when the
advertised shape's composed total is unchanged; a thread with no pin MUST be refused
the same way. A republication no registry accepted changes nothing a negotiation
reads. Where the seller's registries last accepted different rate structures, the
seller MUST refuse openings, rounds and acceptances distinctly until they converge,
and a shape-priced listing no registry has accepted a publication of MUST take no
opening. A registry holding a publication record of a shape-priced listing but
no retained accepted payload counts as holding a different rate structure while
another registry's is known. The buyer may still exit the negotiation.

A buyer MUST refuse an acceptance whose derived payment exceeds its own monetary
ceiling ([`adversarial-design.md`, "A claim is admitted on the first footing that applies"](../../../docs/guidance/engineering/adversarial-design.md#a-claim-is-admitted-on-the-first-footing-that-applies)). A price the buyer derives rather than states MUST price the shape it opens
with, not the listing's advertised shape. Settlement MUST read money only from the
Agreement and its bound mandate, never from the negotiated scalar.

#### Scenario: Family rates change without changing the advertised total

- **WHEN** family rates change after opening so the listing's own total is unchanged
  but a revised shape would have a different price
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

- **WHEN** one of a seller's registries accepted a republication with new rates and
  another refused it
- **THEN** the seller refuses openings, rounds and acceptances on the listing with a
  distinct reason until its resend brings the registries to the same rates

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

### Requirement: A round may revise the capacity shape

A negotiation round after the first MAY carry a revised capacity shape as a child of
`proposal.provision_terms`, in the domain's versioned provision envelope, expressed in the
family-grouped capability shape the domain's schema validates. A round that carries
no revised shape is evaluated against the shape most recently agreed. Effective
provision terms MUST be durably recorded with each seller quote, and continuation
and acceptance MUST resume that quote's terms without mutating the opening. Before pricing
a revised shape the seller MUST evaluate, where its composition provides them,
admissibility, authoritative feasibility, and commercial feasibility, and MUST report
each refusal distinctly. A domain that composes no admissibility or feasibility check
MUST state so in its composition rather than silently evaluating on price alone.
Until a seller composes an authoritative feasibility check, it MUST refuse, with a
distinct reason and before pricing, a requested shape exceeding the listing's
advertised shape on any quantity. A first-round shape that differs from the listing's
is evaluated the same way rather than refused.

#### Scenario: A buyer proposes a smaller shape

- **WHEN** a buyer's counter carries a revised shape within the seller's constraints
- **THEN** the seller evaluates and prices that shape, and the next round's terms
  refer to it

#### Scenario: A revised shape is refused for admissibility

- **WHEN** a revised shape is outside what the seller will consider
- **THEN** the refusal names admissibility, distinct from a feasibility or commercial
  refusal

#### Scenario: A revised shape exceeds the advertised shape

- **WHEN** a seller composes no authoritative feasibility check and a revised shape
  asks for more of any quantity than the listing advertises
- **THEN** the seller refuses it with a reason distinct from admissibility and
  commercial refusals, without pricing it

#### Scenario: A revised shape is unreadable

- **WHEN** a revised shape does not validate against the domain's capability schema
- **THEN** the round is refused at the boundary before any evaluation

#### Scenario: A first-round shape differs from the listing

- **WHEN** a negotiation opens with a shape differing from the listing's advertised
  shape
- **THEN** the seller evaluates it as a proposal rather than refusing it outright

### Requirement: Agreed compute prices carry their unit

Compute price consumers MUST use one core accessor returning the agreed quote and
its unit, `total` or `per_period`, with the selected period available for display.
`Agreement.amount` MUST contain the accepted monetary amount, not the multiplier.
Before acceptance, prepaid quotes MUST use Agreement duration and recurring quotes
one selected option period, preserving upward rounding once and asset amount limits.
The multiplier MUST remain negotiation-transcript state; the accessor MUST return
the accepted amount and label it using the selected option's acceptance-bound billing kind. Every
consumer that spends, caps, displays, recovers or confirms accepted money MUST read it through
the accessor, and each such consumer MUST be tested with a per-period Agreement; no repository
check inventories reads of `Agreement.amount`.

#### Scenario: Sub-hour recurring quote

- **WHEN** a negotiation agrees 10,000 bps and selects PT1M at 2,500,000 USD/6 per hour
- **THEN** acceptance writes the upward-rounded monetary amount 41,667 into the Agreement
- **AND** the accessor returns that accepted 41,667 per period rather than the full maximum-term price

#### Scenario: Prepaid recovery

- **WHEN** an accepted two-hour prepaid Agreement at that rate is recovered
- **THEN** the accessor returns 5,000,000 total from the accepted option

#### Scenario: Publication is repriced before materialization

- **WHEN** the pool rate changes after signed acceptance but before mandate derivation or restart recovery
- **THEN** the accessor returns the accepted monetary amount with the accepted option's unit, and the agreed price does not change
- **AND** recovery and buyer mandate checks verify it against the acceptance-bound rate structure and transcript multiplier, never the current listing

#### Scenario: A money consumer reads a per-period Agreement

- **WHEN** mandate derivation, a buyer cap or display, recovery or confirmation reads an accepted recurring Agreement
- **THEN** each treats `Agreement.amount` as one period's price, as the accessor labels it, never as the deal's total

### Requirement: Acceptance pins the published rate identity

A multiplier-priced compute acceptance MUST bind the agreed multiplier and the same
rate-structure digest pinned at opening in the seller-signed response. Every round
MUST refer to that digest, computed over the publication's `pricing.rate_structure`. The buyer
MUST verify it against the registry's retained seller-signed publication, with historical
signature/context, listing identity, the publication's whole `pricing` object, exact selected
option and transcript-price checks before accepted recovery or mandate use. Missing evidence
MUST fail closed.

#### Scenario: Opening, rounds and acceptance use one publication

- **WHEN** a buyer negotiates a rate-structured listing
- **THEN** opening, every round and acceptance carry the same digest of the published rate structure
- **AND** acceptance binds that digest and the agreed multiplier in its signed response

#### Scenario: A signed acceptance substitutes its rate identity

- **WHEN** the accepted digest differs from the retained seller-signed registry publication or the pin differs from the transcript multiplier
- **THEN** the buyer refuses the acceptance before persistence or funding

#### Scenario: Historical evidence is incomplete

- **WHEN** recovery lacks retained publication proof or the signed acceptance pricing pin
- **THEN** it fails closed rather than substituting a current listing or a seller-returned snapshot
- **AND** Agreement.listing_hash keeps its existing database-listing meaning, a known gap

#### Scenario: Retained pricing differs from the signed publication

- **WHEN** the retained listing's `pricing` object, or the family rates the buyer reads, differ from the seller-signed publication's `pricing`
- **THEN** the buyer refuses the acceptance before persistence or funding

### Requirement: Compute horizons bind both seller bounds

Reserved duration MUST be positive and fit both bounds.

#### Scenario: The full policy is enforced

- **WHEN** a recurring negotiation resolves its final duration
- **THEN** Reserved duration MUST be positive and fit both bounds. Recurring horizons MAY be omitted; default is the least stated relative bound or absolute availability minus resolved start, floored to whole seconds when the limiting bound is a fractional-second `available_until_utc`. Accepted duration/max term MUST equal that default or a shorter selection without rounding, and MUST include at least one whole period. Acceptance MUST refuse expired, excessive or sub-period selections. For a recurring option, acceptance MUST also refuse a horizon whose term end is earlier than `max(floor(accepted_at) + approval_window, start_utc) + delivery_deadline_seconds + period`, naming the minimum horizon that passes, and derivation MUST apply the same inequality to the default horizon so that no advertised recurring option fails it at its default selection.

#### Scenario: The horizon leaves no runway

- **WHEN** a buyer proposes a 15-minute horizon on an option with a 15-minute period, a 15-minute approval window and a 1200-second delivery deadline
- **THEN** acceptance refuses with the minimum horizon of 50 minutes
- **AND** a 50-minute proposal is accepted and a buyer approving at the last permitted instant still receives one whole period after the deadline

#### Scenario: Absolute bound is earlier

- **WHEN** max duration is 48 hours, availability is 20 hours after resolved start and a recurring buyer names no horizon
- **THEN** the signed selection binds duration and max term to 20 hours

#### Scenario: Maximum term is not a whole period

- **WHEN** the effective seller bound or shorter buyer horizon is 125 seconds for a 60-second period
- **THEN** duration and max term bind 125 seconds before signature, without rounding
- **AND** the term end carries its own `settles_through` under the foundation codec: compute presets use `last_boundary` mapped to `end.partialPeriod: returned`, admitted where the mechanism supports it and the composition declares it qualified

#### Scenario: The limiting absolute bound has fractional seconds

- **WHEN** a recurring buyer names no horizon and the limiting bound is an `available_until_utc` 72000.4 seconds after the resolved start
- **THEN** the default horizon binds 72000 seconds rather than being refused

#### Scenario: Reserved term exceeds availability

- **WHEN** a reserved duration fits the relative maximum but ends after absolute availability
- **THEN** acceptance is refused

#### Scenario: Buyer chooses a shorter horizon

- **WHEN** a buyer chooses 10 hours under a 20-hour seller bound
- **THEN** the final identity-bound option and Agreement both bind 10 hours before acceptance
- **AND** no cached or accepted option is silently mutated

### Requirement: The horizon is the Agreement's, and the option is unchanged by it

A recurring selection MUST resolve its horizon into `Agreement.duration_seconds` at acceptance — the buyer's stated horizon, else the earliest listing bound at the agreed start — and the seller's signed acceptance MUST carry the advertised option unchanged, with its advertised ID. The option MUST NOT carry a maximum term of its own. The buyer MUST check `duration_seconds` against both listing bounds at `start_utc` before committing.

#### Scenario: Two buyers accept one option

- **WHEN** two buyers accept the same recurring option at different starts under a 20-hour relative bound
- **THEN** each Agreement carries its own `duration_seconds` and the same option with the same ID

#### Scenario: A horizon exceeds the advertised bound

- **WHEN** a signed acceptance carries `duration_seconds` of 21 hours under an advertised 20-hour bound
- **THEN** the buyer refuses to commit

#### Scenario: A horizon ends after absolute availability

- **WHEN** a signed acceptance's `start_utc + duration_seconds` falls after the listing's `available_until_utc`
- **THEN** the buyer refuses to commit

#### Scenario: The seller resolves an omitted horizon

- **WHEN** a buyer names no horizon and the signed acceptance carries the default bound at its `start_utc`, while its provision terms carry no duration
- **THEN** the buyer accepts, comparing a provision duration with the Agreement's only where the buyer requested one

### Requirement: The negotiation runtime resolves acceptance through a domain hook

The schema-opaque negotiation runtime MUST fix one acceptance instant and, on every acceptance
path, call the optional `resolve_acceptance` domain hook with it before building artifacts or
writing acceptance. The hook MAY refine the Agreement's start and duration and MAY refuse; the
runtime MUST NOT interpret the domain's terms itself.

#### Scenario: A counter is accepted

- **WHEN** a buyer accepts a seller's counter on a recurring option
- **THEN** the runtime calls the domain hook with its fixed acceptance instant before any artifact is built or acceptance persisted, and a refusal leaves no acceptance written

### Requirement: Recurring starts resolve before signature

The terms runtime MUST resolve recurring start_utc to whole-second precision before the final signature, with bound/horizon and canonical option identity fixed. It MUST reject a fractional rate start rather than round accepted bytes. Once-only timestamp handling MUST remain unchanged.

#### Scenario: A recurring start is fractional

- **WHEN** the final recurring proposal carries a fractional-second start
- **THEN** acceptance refuses before signature rather than silently shifting the window

### Requirement: Acceptance checks current rate servicing

Seller acceptance MUST refuse recurring selections if the composition no longer
declares compatible servicing, even if a cached advertised option carries recurring
terms. The refusal MUST precede persistence and use the withdrawn-option/refetch
outcome. The listing MUST NOT be treated as the servicing declaration.

#### Scenario: Cached recurring option after servicing is disabled

- **WHEN** a buyer selects a cached recurring option and composition no longer declares servicing
- **THEN** the seller refuses before persisting acceptance and asks the buyer to refetch

### Requirement: Acceptance holds no capacity under shipped configuration

A storefront running its shipped configuration, which is the defaults packaged with it and, where it has a chart, the chart's own values, MUST NOT reserve capacity for a negotiation at acceptance, whether what is accepted is the buyer's opening or a later counter. Under that configuration, capacity MUST become exclusive to a deal only through the reservation made at its settlement, after the selected mechanism's settlement is verified: a compute deal's settlement placement, as `compute-delivery` requires, or the quota an api-family domain's authority reserves at issuance, which `api-family`'s "Each domain composes the authority kit in its own service root" places in the family's authority library and `api-credits` requires for API credits. A storefront MAY place a hold at acceptance only where its operator configures a positive acceptance-hold duration and the listing is capacity-backed. A hold placed at acceptance charges its holder nothing, which is why none is configured as shipped ([`adversarial-design.md`, "A move that is cheap to make and costly to suffer is priced, or its abuse is bounded"](../../../docs/guidance/engineering/adversarial-design.md#a-move-that-is-cheap-to-make-and-costly-to-suffer-is-priced-or-its-abuse-is-bounded)). Such a hold MUST lapse at its expiry unless settlement commits it, and settlement MUST NOT depend on one to reserve.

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

## Evidence

- Selection-scalar openings and materialized-plan checks: `kit/policy/tests/unit/test_selection_scalar.py`, `kit/alkahest/tests/unit/test_selected_escrow_plan.py`, and, against the served storefront, `domains/vms/storefront/tests/integration/test_buyer_selection_negotiation.py`.

- Synchronous new/continue HTTP behavior and lossless uint256-domain persistence: `domains/vms/storefront/tests/integration/test_negotiate_controller.py`.
- Thread message ordering, terminal detection, exact message authorship, and uint256-domain storage: `domains/vms/storefront/tests/unit/test_negotiation_thread.py`.
- Policy-chain primitives: `kit/policy/tests/unit/test_negotiation_strategy.py`.
- Agreed-term commit and authenticated administrator authorship: `domains/vms/storefront/tests/unit/services/test_negotiation_service.py` and `domains/vms/storefront/tests/integration/test_negotiations_api.py`.
- Fail-closed recovery ownership: `core/buyer/tests/unit/test_identity_recovery.py`.
- Immutable listing-to-thread inheritance, cross-domain rejection, exact contract resolution, and restart binding: `core/storefront/tests/unit/test_domain_registry.py`.
- No hold at acceptance without a configured duration, one hold of the agreed capacity with one, and none on an unbacked listing: `domains/vms/storefront/tests/integration/test_vm_multiplier.py`, `domains/apicredits/storefront/tests/integration/test_sync_negotiation.py`, `domains/bare_metal/storefront/tests/test_http_negotiation.py`, and `kit/resource-pools-contracts/tests/unit/test_backing.py`; settlement's reserve with no hold, and its end when no capacity is found: `domains/compute/delivery/tests/integration/test_drive_commit.py`.

The complete live VM/bare-metal restart proof is owned by the multi-domain system lane and remains gated on the production bare-metal contribution.
