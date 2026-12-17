## MODIFIED Requirements

### Requirement: The delivery deadline is the availability term the clause sets within the site's ceiling

`delivery_deadline_seconds` MUST be a positive integer: the seconds after the later of the commitment instant and the Agreement start within which the resource is available to the buyer, as the storefront's durable `available` record. A compute option whose mechanism has a lifecycle adapter and that does not carry the paid-term delivery term MUST carry the deadline its settlement clause configures, which the seller's deal-servicing journal files non-delivery at, never above the delivery deadline its site's pool resolves; where the clause configures none, it MUST carry the pool's value; with neither, it MUST omit the term. An option carrying the paid-term delivery term MUST NOT carry `delivery_deadline_seconds`. The site's activation deadline is the seller's capacity safeguard, recorded from the site's own commit, and is not the buyer's deadline. A default buyer MUST refuse such an option without either term, unless explicitly opted out.

#### Scenario: A default buyer meets an option without a deadline

- **WHEN** a default buyer is offered a compute Arkhai payments option with neither `delivery_deadline_seconds` nor the paid-term delivery term
- **THEN** it refuses the option unless its operator has explicitly opted out

#### Scenario: A clause promises less than the site's ceiling

- **WHEN** a seller's clause configures 1200 seconds for a pool that resolves 1800
- **THEN** the option carries 1200 seconds, and the seller's journal files non-delivery at 1200 seconds after the later of the commitment instant and the Agreement start

### Requirement: Non-delivery is established at the delivery deadline

Non-delivery MUST be established when `available` is not durably recorded by the deal's deadline, whether or not the term continues and whatever the site's activation phase. Under the existing rule the deadline is the earlier of the Agreement's term end and `delivery_deadline_seconds` after the later of the commitment instant and `start_utc`. Under the paid-term rule it is the commitment instant plus `readiness_seconds` for an immediate deal and `start_utc` for a scheduled one. End service MUST then refuse a new billing start; a `start` the payment authority accepted before the deadline MUST stand as history, remedied by the seller's `delivery_end` filing, not a local reversal. The absence of a verification or availability record MUST NOT by itself be read as non-delivery anywhere but in end service's own deadline rule.

#### Scenario: The term ends before the deadline

- **WHEN** an existing-rule Agreement's term ends before its delivery deadline and `available` was never recorded
- **THEN** non-delivery is established at the term end

#### Scenario: An immediate paid-term deal passes its readiness allowance

- **WHEN** an immediate paid-term deal committed at 12:00 with a readiness allowance of 1800 seconds has no `available` record at 12:30
- **THEN** non-delivery is established after 12:30 and its never-delivered filing is journaled at the Agreement start

## ADDED Requirements

### Requirement: The paid-term rule is explicit in the signed terms

A compute option offering the paid-term rule MUST carry `lifecycle.delivery` with `version` 1 and a positive `readiness_seconds`, and is offered only on Arkhai payments options priced as a prepaid `once` part. An Agreement under such an option MUST carry `paid_term_start`, `verified_delivery` for an immediate deal and `start_utc` for a scheduled one, and an Agreement under any other option MUST NOT carry it. An immediate deal's paid term MUST be its verified instant through that instant plus `duration_seconds`; a scheduled deal's MUST be its signed window. An Agreement without the term MUST keep the existing rule, and existing legacy options MUST keep their own option identity and terms. Lifecycle query projections MUST expose `readiness_seconds`.

#### Scenario: A deployed buyer meets a paid-term option

- **WHEN** a `marketplace-v0.5.0` buyer reads a listing offering a paid-term option beside a legacy option
- **THEN** it refuses only the paid-term option, before any acceptance, and can still select and accept the legacy option

#### Scenario: An earlier Agreement is serviced after the upgrade

- **WHEN** a storefront that offers the paid-term rule services an Agreement signed with `delivery_deadline_seconds`
- **THEN** that deal's window, deadline, availability, billing, filing and refund paths are those of the existing rule

### Requirement: The paid-term rule is offered only on current evidence of every party's support

A storefront MUST offer the paid-term rule only when its configuration selects a qualified payments contract revision, and MUST publish and accept a paid-term option only while current authoritative evidence shows that the payments service serves that revision, that the revision maps the paid-term rule, that the deal's site supports preparation windows, and that the option's dispute authority advertises the automatic `delivery_end` remedy for it. At each acceptance, before the mandate is returned for approval, the storefront MUST read that evidence for the case and refuse with a named reason when any is absent or stale. The buyer half MUST refuse a paid-term option whose dispute authority does not advertise the remedy. The rule MUST be off by default.

#### Scenario: The dispute authority stops advertising the remedy

- **WHEN** a buyer accepts a paid-term option after its dispute authority's current advertisement no longer names the remedy
- **THEN** the storefront refuses the acceptance with a named reason before any mandate is approved, and nothing is charged

### Requirement: A paid-term deal's only return is the dispute authority's ruling

On a deal under the paid-term rule, non-delivery MUST be returned only through the seller's journaled `delivery_end(cause=payee, delivered=false)` filing and the dispute authority's ruling; a storefront MUST refuse a seller refund and the `refund` failure action on such a deal, and MUST NOT send a stop or reversal of its own. A remedy the authority leaves to an operator MUST stay visible on the deal's outstanding codes.

#### Scenario: A paid-term deal is never delivered

- **WHEN** a paid-term deal reaches its deadline with nothing available
- **THEN** its never-delivered filing is dispatched to its dispute authority and no reversal is sent by the storefront
- **AND** a seller refund requested for the deal is refused

### Requirement: The buyer reads its deal's delivery record through a signed delivery read

A compute storefront MUST serve `lifecycle_buyer_delivery_read` at `GET /api/v1/negotiations/{negotiation_id}/lifecycle/delivery`, admitted as the buyer's lifecycle read is and refused to any principal but the Agreement's buyer, answering the negotiation, commitment reference, Agreement digest, the rule and paid-term mode, the first recorded availability as `recorded` with its instant or `none_recorded` with none, the paid term where one exists, the verification evidence item where one is journaled, and the recorded end. It MUST return no credential. `none_recorded` MUST state only that no availability was recorded, and the recorded end and the authority's outcome MUST remain the deal's outcome. The existing `lifecycle_buyer_read` and its response MUST be unchanged.

#### Scenario: A deal ended with nothing recorded

- **WHEN** the buyer reads the delivery record of a deal that ended at its deadline with nothing available
- **THEN** the answer is signed, names the Agreement digest, states `none_recorded`, and carries the recorded non-delivery end

#### Scenario: A deployed client reads the existing lifecycle read

- **WHEN** a `marketplace-v0.5.0` buyer reads a deal through `lifecycle_buyer_read` on an upgraded storefront
- **THEN** the response parses under its strict model exactly as before

### Requirement: Surrender receipts state delivery from the retained record

A storefront's signed `delivery_end` claim in a surrender receipt MUST state `delivered` from the deal's retained `available_at`, `false` where none was recorded.

#### Scenario: A buyer surrenders before delivery

- **WHEN** a buyer surrenders a deal with no `available` record
- **THEN** the receipt's embedded claim states `delivered: false` and `cause: payer`
