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

### Requirement: Mandate holds and approval follow the option's timing

Every `once` hold MUST last at least its part end plus the option's `adjudication.dispute_window_seconds`; prepaid service ends at Agreement term end under the existing rule, and at the end "A paid-term mandate's once part ends at the latest end its term can reach" states under the paid-term rule, and setup encodes its end at Agreement start, clamped effectively to approval if later. Every `rate` hold MUST be `{afterStop: dispute_window}`, so each earned amount stays held until its part's stop plus the window, and every rate part MUST end at `start_utc + duration_seconds`. Approval MUST expire after the option's `approval_window`, which readers also accept under the released name `window`. Each part MUST carry `maxHoldExtension` from `adjudication.case_hold_max_seconds`, `null` when unbounded. A hosted option MUST NOT carry `bond` until payments can hold a seller-funded part.

#### Scenario: An unbounded case hold

- **WHEN** an option's `adjudication.case_hold_max_seconds` is `null`
- **THEN** every part of its mandate carries `maxHoldExtension: null`

#### Scenario: A rate part's hold follows its stop

- **WHEN** a rate mandate is derived
- **THEN** its rate part's hold is `{afterStop: dispute_window}` and its end is the Agreement's absolute term end, however late the part starts

#### Scenario: An immediate paid-term once part's hold

- **WHEN** an immediate paid-term mandate is derived whose once part ends 17100 seconds after acceptance
- **THEN** its once hold lasts at least until that end plus the dispute window, not the Agreement's `start_utc + duration_seconds` plus the window

### Requirement: The payments mandate is derived exactly from the Agreement

The mandate MUST be derived only from the exact accepted Agreement, binding its JCS hash, deterministic transaction ID, parties, asset, amounts, part shapes, authorities, holds, caps and approval window. Buyer and seller MUST derive the same mandate under the selected mechanism's vendored contract; unsupported bonds or terms MUST refuse. Rate authorities and term ends MUST use the deal-lifecycle codec. Every part MUST carry its own lifecycle authorities and its maximum hold extension, null where the accepted terms leave the case hold uncapped; the mandate MUST NOT carry mandate-level authorities, and a stored mandate that does is refused, never rewritten.

#### Scenario: Hold and approval expiry follow the accepted timing

- **WHEN** a seller derives a mandate from an Agreement under the existing rule accepted at `accepted_at`
- **THEN** each prepaid once part has absolute end start_utc + duration_seconds and hold {afterStop: dispute_window}; approval expires at floor(accepted_at) + approval_window, and fractional Agreement timestamps stay unchanged in its deal hash
- **AND** delayed approval does not shift the part end or replace the stop-relative hold with a duration from acceptance

#### Scenario: A paid-term Agreement's part end follows its rule

- **WHEN** a seller derives a mandate from an immediate paid-term Agreement accepted at `accepted_at`
- **THEN** its prepaid once part has the absolute end `ceil(approval expiry + readiness_seconds + duration_seconds)`, the approval expiry being floor(accepted_at) + approval_window, and hold {afterStop: dispute_window}
- **AND** delayed approval does not shift the part end, which is fixed by the approval expiry rather than the approval

#### Scenario: A once mandate is derived

- **WHEN** a mandate is derived from an option with one `once` part and no `early_termination`
- **THEN** it has no `start` or `stop` authority, only the dispute authority may `extend` or `lift`, and its hold ends no earlier than the dispute window after the term end

#### Scenario: A hosted option names a bond

- **WHEN** a seller configures a hosted option with `bond`
- **THEN** the builder refuses to emit it, naming the unsupported term

#### Scenario: A mixed mandate is derived

- **WHEN** a rate option includes setup_amount
- **THEN** setup once precedes rate, each with per-part authorities and maxHoldExtension
- **AND** setup's encoded end is Agreement start, effectively clamped to approval if later, both holds are afterStop plus dispute window, and approval expiry still uses approval_window

#### Scenario: The part's own authorities grant nothing beyond the accepted rights

- **WHEN** a seller derives a mandate and the buyer checks it
- **THEN** both derive the identical mandate: each once part authorizes no start or stop, each rate part derives its start and stop entries only from the accepted rights, reverse is limited to the seller and dispute authority, only the dispute authority extends holds, and each part states its accepted maxHoldExtension, null when unbounded
- **AND** there are no mandate-level authorities

#### Scenario: A mandate in the previous wire is refused

- **WHEN** stored settlement data or a counterparty's mandate carries mandate-level `authorities`, or a part without its own authorities or maximum hold extension
- **THEN** it is refused before any approval or verification, and the stored Agreement bytes and mandate are left as they are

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
