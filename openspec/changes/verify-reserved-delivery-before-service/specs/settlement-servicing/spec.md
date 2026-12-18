## MODIFIED Requirements

### Requirement: Only the seller refunds a held payment

A refund MUST be seller-initiated through `reverse`. `reverse` is authorized for the seller and the agreement's dispute authority, which uses it only to apply outcomes, and never for the buyer. A full refund MUST keep its ordering against delivery start; a partial `reverse` that leaves money held, such as a discount on a running deal, MUST record no refund intent and change no deal status. The payments service releases an un-reversed hold without a settlement-service call. On a deal whose Agreement carries `paid_term_start`, a seller-authenticated refund request and the `refund` failure action MUST be refused, and its return MUST be only the dispute authority's ruling on the seller's `delivery_end` filing.

#### Scenario: Seller operator refunds a held payment

- **WHEN** a seller-authenticated refund request names an accepted payment deal
  with a verified receipt and still-held funds
- **THEN** the storefront records refund intent, requests `reverse` for that
  transaction, and records the deal refunded; repeats return the same result
  without a second reversal

#### Scenario: Refund and delivery start race

- **WHEN** a refund request and the start of delivery for the same deal overlap
- **THEN** exactly one transition wins: if refund intent was recorded first,
  delivery does not start; if delivery started first, the refund proceeds and
  the deal records both the delivery and the refund

#### Scenario: A seller discounts a running deal

- **WHEN** a seller submits a `reverse` of a quarter of a delivered deal's held payment
- **THEN** the storefront sends one partial `reverse` for that amount, records no refund intent, and leaves the deal's status and lease unchanged

#### Scenario: Only the seller initiates a refund

- **WHEN** delivery fails, the seller voluntarily corrects an unentitled end, or a buyer requests settlement after any outcome
- **THEN** no storefront issues `reverse` unless a seller-authenticated refund request names the deal, or the seller has enabled the `refund` failure action and the deal failed before any delivery; otherwise a committed deal's failure or correction is filed as delivery_end with the agreement's dispute authority, with no stop or reverse for it, and a buyer disputing the account files a case

#### Scenario: A paid-term deal is refunded by the seller

- **WHEN** a seller-authenticated refund request names a deal whose Agreement carries `paid_term_start`, or such a deal fails with the `refund` failure action enabled
- **THEN** the storefront refuses the refund, sends no `reverse`, and the deal's return follows its `delivery_end` filing

## ADDED Requirements

### Requirement: A paid-term mandate's once part ends at the latest end its term can reach

For an Agreement under the paid-term rule, the payments kit MUST derive the prepaid `once` part's end as `ceil(approval expiry + readiness_seconds + duration_seconds)` for an immediate deal and `ceil(start_utc + duration_seconds)` for a scheduled one, with its hold after that end by the dispute window, and each buyer MUST re-derive it exactly before approval. An Agreement under the existing rule MUST keep its existing derivation, a fractional `start_utc` included.

#### Scenario: An immediate paid-term mandate

- **WHEN** an immediate paid-term Agreement of 14400 seconds with a readiness allowance of 1800 seconds is accepted with an approval expiry 900 seconds after acceptance
- **THEN** its once part ends 17100 seconds after acceptance, and a buyer re-deriving it obtains the same end

#### Scenario: An existing Agreement with a fractional start

- **WHEN** an existing-rule Agreement signed with a fractional `start_utc` is mapped after the upgrade
- **THEN** its payment boundary is rounded up to the whole second as before, and its signed Agreement is unchanged

### Requirement: Bare-metal settlement reads the signed duration from the Agreement

The bare-metal settlement service MUST take a deal's paid duration from the Agreement's agreed top-level projection, and MUST NOT refuse a settlement message that omits `duration_seconds` when the Agreement's signed duration is the resolved one; the original signed terms MUST be kept unchanged.

#### Scenario: An authored duration was omitted

- **GIVEN** a bare-metal on-demand option whose authored `duration_seconds` was omitted, signed with the resolved 86400 seconds and approved
- **WHEN** settlement is requested with a message that carries no `duration_seconds`
- **THEN** settlement proceeds with 86400 seconds, and an exact retry adopts the same commitment
