## MODIFIED Requirements

### Requirement: A settlement option states price, settlement and lifecycle

A settlement option MUST state its `price` (`asset`, `rates`; absent on a rateless option) and `settlement` (a `schema` naming the mechanism, its parameters flat beside it, none named `schema`), and MAY state a `lifecycle` carrying adjudication (version, dispute, dispute_window_seconds, case_hold_max_seconds), early_termination (version, payer/payee entitlements with notice_seconds/settles_through, term-end settles_through, premature_stop_penalty), `delivery_deadline_seconds`, delivery (version, readiness_seconds) and reserved bond. An option MUST NOT carry both `delivery_deadline_seconds` and `delivery`.

#### Scenario: A lifecycle option is encoded

- **WHEN** a seller publishes an Arkhai payments option with a one-day dispute window and a payer entitlement
- **THEN** the option carries `price`, `settlement` and `lifecycle` as three objects, `settlement.schema` names the mechanism with its parameters beside it, and `lifecycle` holds the adjudication and early_termination terms

#### Scenario: A paid-term option is encoded

- **WHEN** a seller publishes a prepaid paid-term option with a readiness allowance of 1800 seconds
- **THEN** its `lifecycle` carries `delivery` with `version` 1 and `readiness_seconds` 1800, and no `delivery_deadline_seconds`

### Requirement: The delivery deadline is the availability term the clause sets within the site's ceiling

`delivery_deadline_seconds` MUST be a positive integer: the seconds after the later of the commitment instant and the Agreement start within which the resource is available to the buyer, as the storefront's durable `available` record. A compute option whose mechanism has a lifecycle adapter and that does not carry the paid-term delivery term MUST carry the deadline its settlement clause configures, which the seller's deal-servicing journal files non-delivery at, never above the delivery deadline its site's pool resolves; where the clause configures none, it MUST carry the pool's value; with neither, it MUST omit the term. An option carrying the paid-term delivery term MUST NOT carry `delivery_deadline_seconds`, and its `readiness_seconds` MUST NOT exceed the delivery deadline its site's pool resolves. The site's activation deadline is the seller's capacity safeguard, recorded from the site's own commit, and is not the buyer's deadline. A default buyer MUST refuse such an option without either term, unless explicitly opted out.

#### Scenario: A default buyer meets an option without a deadline

- **WHEN** a default buyer is offered a compute Arkhai payments option with neither `delivery_deadline_seconds` nor the paid-term delivery term
- **THEN** it refuses the option unless its operator has explicitly opted out

#### Scenario: A clause promises less than the site's ceiling

- **WHEN** a seller's clause configures 1200 seconds for a pool that resolves 1800
- **THEN** the option carries 1200 seconds, and the seller's journal files non-delivery at 1200 seconds after the later of the commitment instant and the Agreement start

#### Scenario: A readiness allowance exceeds the site's ceiling

- **WHEN** a seller configures a paid-term readiness allowance of 3600 seconds for a pool that resolves 1800
- **THEN** no paid-term option is published for that pool

### Requirement: Non-delivery is established at the delivery deadline

Non-delivery MUST be established when `available` is not durably recorded by the deal's deadline, whether or not the term continues and whatever the site's activation phase. Under the existing rule the deadline is the earlier of the Agreement's term end and `delivery_deadline_seconds` after the later of the commitment instant and `start_utc`. Under the paid-term rule an immediate deal's deadline is the commitment instant plus `readiness_seconds`; a scheduled deal's is `start_utc` when it is not armed by then, and otherwise the earlier of the instant its opening probe fails and `start_utc` plus the reconciliation bound of `paid_term.v1`. End service MUST then refuse a new billing start; a `start` the payment authority accepted before the deadline MUST stand as history, remedied by the seller's `delivery_end` filing, not a local reversal. The absence of a verification or availability record MUST NOT by itself be read as non-delivery anywhere but in end service's own deadline rule.

#### Scenario: The term ends before the deadline

- **WHEN** an existing-rule Agreement's term ends before its delivery deadline and `available` was never recorded
- **THEN** non-delivery is established at the term end

#### Scenario: An immediate paid-term deal passes its readiness allowance

- **WHEN** an immediate paid-term deal committed at 12:00 with a readiness allowance of 1800 seconds has no `available` record at 12:30
- **THEN** non-delivery is established after 12:30 and its never-delivered filing is journaled at the Agreement start

#### Scenario: A scheduled paid-term deal cannot be reconciled

- **WHEN** an armed scheduled paid-term deal starting at 09:00 has no accepted opening probe journaled by 09:05
- **THEN** non-delivery is established at 09:05 and its never-delivered filing is journaled at the Agreement start

#### Scenario: A scheduled deal's opening was journaled but its availability was not

- **WHEN** an armed scheduled paid-term deal starting at 09:00 journals an opening probe accepted at 09:00:00.4, and its storefront stops before recording `available` and recovers at 09:10
- **THEN** non-delivery is established at 09:05, recorded at recovery, and the full return is filed although the buyer may have had access

### Requirement: Dispute timing terms are bounded

`case_hold_max_seconds` MUST be a nonnegative integer or `null`. A `dispute_window_seconds` or `case_hold_max_seconds` below the dispute authority's advertised minimum MUST be refused at publication and by the buyer. On a compute option, `dispute_window_seconds` MUST be at least `delivery_deadline_seconds` plus the authority's minimum window, and on a paid-term option at least the larger of `readiness_seconds` and the reconciliation bound of `paid_term.v1` plus the authority's minimum window, so no `once` part pays out before non-delivery can be established and filed on; publication and the buyer MUST refuse an option failing this.

#### Scenario: A negative case hold is refused

- **WHEN** a seller configures `case_hold_max_seconds: -1`
- **THEN** publication refuses the option

#### Scenario: A zero case hold is below the minimum

- **WHEN** a seller configures `case_hold_max_seconds: 0` for an authority that advertises `null` as its minimum
- **THEN** publication refuses the option

#### Scenario: The dispute window ends before the delivery deadline can be filed on

- **WHEN** a compute option carries a one-hour dispute window, a three-hour delivery deadline and an authority advertising a one-day minimum window
- **THEN** publication refuses the option, naming the window that would let its setup part pay out before the seller could be found late, and a buyer offered it refuses it

#### Scenario: A supported shorter authority minimum still covers delivery timing

- **WHEN** an authority advertises a sixty-second minimum and a compute option has a
  six-hundred-second delivery deadline
- **THEN** publication and the buyer refuse a dispute window below six hundred and
  sixty seconds and accept that threshold when all other terms are valid
- **AND** the payment hold derives from the full accepted window, not only the
  authority minimum

#### Scenario: A paid-term option's window covers both deadlines

- **WHEN** an authority advertises a sixty-second minimum and a paid-term option carries a readiness allowance of 120 seconds
- **THEN** publication and the buyer refuse a dispute window below 360 seconds, the reconciliation bound of 300 seconds being the larger, and accept 360 seconds when all other terms are valid

### Requirement: Receipts embed reusable signed claims

For selected buyer surrender, end_delivery MUST embed SignedDeliveryEndClaim(cause=payer, delivered) at durable receipt time, its `delivered` stated from the deal's retained `available_at`, `false` where none was recorded, signed by Agreement.seller through its dispute adapter. An earlier selected end MUST suppress the claim and automatic payer filing. Same-key retry MUST preserve claim/proof while surrender stays selected. The buyer MUST verify/retain it and MAY later file Filing.concurrence. It MUST NOT claim the receipt attests earlier time ([`adversarial-design.md`, "A signed record is its signer's claim"](../../../../../docs/guidance/engineering/adversarial-design.md#a-signed-record-is-its-signers-claim)).

#### Scenario: Payments is unreachable

- **WHEN** end_delivery returns its signed claim while the buyer's own stop is pending
- **THEN** the buyer can file receipt concurrence for the mechanical rule without a later seller response, and still reports separate stop/case progress

#### Scenario: A buyer surrenders before delivery

- **WHEN** a buyer surrenders a deal with no `available` record
- **THEN** the receipt's embedded claim states `delivered: false` and `cause: payer`

#### Scenario: A buyer surrenders after delivery

- **WHEN** a buyer surrenders a deal whose `available_at` was recorded
- **THEN** the receipt's embedded claim states `delivered: true` and `cause: payer`

### Requirement: Payee-caused ends return held unserved value

For cause=payee, SCM MUST file the fixed delivery-end claim and evidence with the Agreement's authority, preserve its signed outcome and forward any delivery end to end service. The filer MUST NOT compute or apply stops, unserved-share reversals or penalties; those remedies belong to the external authority. On an Agreement under the paid-term rule the authority's remedy for a cause=payee claim, delivered or not, ruled on a `payee_filed` or `payee_signed` basis, is the full return that "A paid-term deal is returned in full on non-delivery and on a seller's early end" states, never an unserved share; a cause=payee claim the buyer filed alone is ruled by the authority's operator, as "A paid-term deal is returned in full on non-delivery and on a seller's early end" states.

#### Scenario: The seller files its failure

- **WHEN** the payee files delivery_end(cause=payee)
- **THEN** the seller half files the fixed claim and evidence, computes and sends no stop, reversal or penalty, and forwards to end service any delivery end the signed outcome carries

## ADDED Requirements

### Requirement: The paid-term rule is explicit in the signed terms

A compute option offering the paid-term rule MUST carry `lifecycle.delivery` with `version` 1 and a positive `readiness_seconds`, and is offered only on Arkhai payments options priced as a prepaid `once` part. An Agreement under such an option MUST carry `paid_term_start`, `verified_delivery` for an immediate deal and `start_utc` for a scheduled one, and an Agreement under any other option MUST NOT carry it. An immediate deal's paid term MUST be its durable `available_at` through that instant plus `duration_seconds`; a scheduled deal's MUST be its signed window. An Agreement without the term MUST keep the existing rule, and existing legacy options, rate options among them, MUST keep their own option identity and terms. Lifecycle query projections MUST expose `readiness_seconds`.

#### Scenario: A deployed buyer meets a paid-term option

- **WHEN** a `marketplace-v0.5.0` buyer reads a listing offering a paid-term option beside a legacy option
- **THEN** it refuses only the paid-term option, before any acceptance, and can still select and accept the legacy option

#### Scenario: An earlier Agreement is serviced after the upgrade

- **WHEN** a storefront that offers the paid-term rule services an Agreement signed with `delivery_deadline_seconds`
- **THEN** that deal's window, deadline, availability, billing, filing and refund paths are those of the existing rule

### Requirement: The paid-term rule is offered only on signed support valid through approval

A storefront MUST offer the paid-term rule only when its configuration selects a qualified payments contract revision. At each acceptance of a paid-term option, before the mandate is returned for approval, it MUST require a support statement from the payments service and one from the option's dispute authority, each signed by the pinned identity, naming the selected revision and `paid_term.v1`, with `issued_at` not after its own clock and `valid_until` at or after the approval expiry plus the clock bound `b`, a key of `compute-delivery`'s configuration; for a scheduled acceptance, the site's signed projection stating support for preparation windows; and its provisioning service's signed status read stating support for `compute.endpoint-identity` schema version 1, and, for a scheduled acceptance, for the gated fulfillment. Anything absent, unsigned, under another identity, of another revision, expired or unreadable MUST refuse the acceptance with a named reason. Each buyer MUST fetch both external statements again immediately before approving and approve only while both meet the same rules on its own clock. Both checkpoints MUST keep the statement bytes they relied on as evidence items. A legacy option and an existing Agreement MUST trigger none of these reads. The rule MUST be off by default, and a fixture's statement MUST NOT enable it in any hosted environment.

#### Scenario: The dispute authority's statement lapses before approval

- **WHEN** a paid-term option is accepted, and the dispute authority's statement the buyer fetches immediately before approval expires before the approval expiry
- **THEN** the buyer does not approve, and nothing is charged

#### Scenario: An unsigned statement

- **WHEN** a payments support statement arrives without a valid signature by the pinned identity
- **THEN** the storefront refuses the acceptance naming the payments statement, before any mandate is returned

#### Scenario: A site withdraws support after acceptance

- **WHEN** a deal's site stops supporting preparation windows after its acceptance and the deal cannot be delivered
- **THEN** non-delivery is established as the seller's, and the full return is filed

#### Scenario: Provisioning predates the gate

- **WHEN** a buyer accepts a scheduled paid-term option and the seller's provisioning service's signed status read states no support for the gated fulfillment
- **THEN** the storefront refuses the acceptance naming provisioning's support, before any mandate is returned

#### Scenario: An immediate acceptance on a site without preparation windows

- **WHEN** a buyer accepts an immediate paid-term option on a site whose signed projection states no support for preparation windows
- **THEN** the site's support for preparation windows is not required, and the acceptance proceeds on the other checks

### Requirement: A paid-term deal is returned in full on non-delivery and on a seller's early end

On a deal under the paid-term rule, the return MUST be made only through the seller's journaled `delivery_end(cause=payee)` filing and the dispute authority's ruling, the claim's shape unchanged and the deal's evidence items appended to the case. The rule MUST be offered only with an authority whose signed statement advertises, for `paid_term.v1`, the full return on non-delivery and on a seller's early end: zero net charge to the buyer, no fee retained, no seller earnings and no open extension. Non-delivery and every early end the seller causes, after use or not and whether the time used is agreed or disputed, MUST be filed for that full return. The authority's statement MUST advertise that full return as mechanical only for a claim ruled on a `payee_filed` or `payee_signed` basis; a cause=payee claim the buyer filed alone, without the seller's signature, is ruled by the authority's operator, who returns the payment in full where the seller caused the end or failed to deliver, and the buyer's assertion alone MUST NOT establish that entitlement, nor the seller's silence pay it. A ruling that returns less MUST NOT be treated as settled and MUST stay visible on the deal's outstanding codes. A storefront MUST refuse a seller refund and the `refund` failure action on such a deal, and MUST NOT send a stop or reversal of its own. A buyer's own end MUST be ruled as on any other deal. Rate deals and Agreements under the existing rule MUST be unchanged.

#### Scenario: An immediate deal is never usable

- **WHEN** an immediate paid-term deal reaches its deadline with nothing available
- **THEN** its never-delivered filing is dispatched to its dispute authority, no reversal is sent by the storefront, and the lane's authority double returns the entire once payment with no fee retained
- **AND** a seller refund requested for the deal is refused

#### Scenario: A scheduled deal is not armed by its start

- **WHEN** a scheduled paid-term deal has no arming evidence at its start
- **THEN** its never-delivered filing is dispatched and the entire once payment is returned

#### Scenario: A scheduled deal's opening is not evidenced

- **WHEN** an armed scheduled paid-term deal's opening probe fails
- **THEN** its never-delivered filing is dispatched and the entire once payment is returned, though it was armed

#### Scenario: The seller ends a deal after use

- **WHEN** the seller ends an immediate or scheduled paid-term deal two hours into its four-hour term, both parties agreeing on the time used
- **THEN** its `delivery_end(cause=payee, delivered=true)` filing is dispatched and the entire once payment is returned, with no fee or earnings retained

#### Scenario: A buyer files a seller-caused end alone

- **WHEN** the buyer of a paid-term deal files `delivery_end(cause=payee)` without the seller's signature, and the seller files nothing
- **THEN** the authority does not rule it mechanically: its operator rules it, returning the entire once payment with no fee where the seller failed to deliver or caused the end, and nothing is paid on the buyer's assertion or the seller's silence alone

#### Scenario: A claim is filed twice

- **WHEN** the same paid-term deal's filing is dispatched again after a lost answer
- **THEN** the equal claim adopts the case already filed, and nothing beyond the once payment is returned

#### Scenario: A lesser ruling

- **WHEN** the authority rules a paid-term deal's filing returning less than the once payment
- **THEN** the deal is not settled and its outstanding codes show the remedy held

### Requirement: The buyer reads its deal's delivery record through a signed delivery read

A compute storefront MUST serve `lifecycle_buyer_delivery_read` at `GET /api/v1/negotiations/{negotiation_id}/lifecycle/delivery`, admitted as the buyer's lifecycle read is and refused to any principal but the Agreement's buyer, answering the negotiation, commitment reference, Agreement digest (the SHA-256 of the Agreement's canonical JSON (RFC 8785), as a delivery-end claim's `agreement` states it), the rule and paid-term mode, the first recorded availability as `recorded` with its instant — and, for a scheduled deal, its `opened_at` — or `none_recorded` with none, the paid term where one exists, the arming and verification evidence items where journaled, and the recorded end. It MUST return no credential, and no endpoint, port or tenant user: the evidence items carry those only as digests. `none_recorded` MUST state only that no availability was recorded, and the recorded end and the authority's outcome MUST remain the deal's outcome. The existing `lifecycle_buyer_read` and its response MUST be unchanged.

#### Scenario: A deal ended with nothing recorded

- **WHEN** the buyer reads the delivery record of a deal that ended at its deadline with nothing available
- **THEN** the answer is signed, names the Agreement digest, states `none_recorded`, and carries the recorded non-delivery end

#### Scenario: A buyer reads before availability

- **WHEN** the buyer of an immediate paid-term deal whose pass is journaled reads its delivery record before `available` is recorded
- **THEN** the answer carries the verification item with the endpoint, tenant user and buyer key as digests only, and no host, port or user is disclosed

#### Scenario: A deployed client reads the existing lifecycle read

- **WHEN** a `marketplace-v0.5.0` buyer reads a deal through `lifecycle_buyer_read` on an upgraded storefront, after its first availability and its end were recorded
- **THEN** the response parses under its strict model exactly as before
