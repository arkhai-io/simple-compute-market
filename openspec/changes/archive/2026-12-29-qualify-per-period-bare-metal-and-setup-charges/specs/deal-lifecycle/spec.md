## ADDED Requirements

### Requirement: An option may name its authority's rule system

`adjudication` MAY carry `rule_system`, the name of a rule system of the authority its `dispute` names, matching `^[a-z0-9][a-z0-9_-]{0,63}$`. A builder MUST set it to the one the authority's entry states, and MUST omit the key, never carrying a null, where the entry states none. A malformed name or a null MUST make a builder refuse to emit the option and a buyer refuse to select it. The name MUST be part of the option's identity and of the Agreement as every adjudication term is, so later configuration never moves an accepted deal's rule system. A role MUST file, append, contest and service a deal the same whether its Agreement names a rule system or none: which rule system a case takes, and who rules under it, are the authority's.

#### Scenario: The entry states a rule system

- **WHEN** a storefront builds an option under an authority whose entry states `rule_system = "mechanical-only"`
- **THEN** the option and an Agreement on it carry `adjudication.rule_system` `mechanical-only`, beside `dispute`, under adjudication version 1

#### Scenario: The entry states no rule system

- **WHEN** a storefront builds an option under an authority whose entry states no `rule_system`
- **THEN** the option's `adjudication` has no `rule_system` key, and its bytes and option id equal those of the same option built where the term does not exist

#### Scenario: A seller changes its rule system

- **WHEN** a seller changes its entry's `rule_system` while a deal is running
- **THEN** new options name the new one under a new option id, and the running deal's Agreement keeps the one it named

### Requirement: An evidence item names the party that produced it

Every evidence item a role files or appends MUST name as its producer the party that produced its bytes, as the caller packaging it states: a storefront's own evidence the seller, a buyer's own evidence the buyer, and another service's signed document that service. The mediation kit MUST package every item, filed or appended, through one function, from the item's kind, producer, time and exact bytes, and MUST NOT infer the producer from the Agreement.

#### Scenario: A buyer appends evidence

- **WHEN** the buyer's half appends the buyer's own evidence to its open case
- **THEN** each item names the buyer as its producer, not the Agreement's seller

#### Scenario: A payments-signed snapshot is attached

- **WHEN** a filing over a part its payer stopped carries the stop's payments-signed snapshot
- **THEN** the item's kind is `arkhai.payments.signed-snapshot.v1`, its producer the payments service's identity, its bytes the canonical JSON of the whole signed object, snapshot and proof, as verified, and its `sha256` the digest of those bytes

## MODIFIED Requirements

### Requirement: Setup returns by delivered for either cause

SCM MUST encode setup's once end at Agreement start and send delivered from retained availability/end evidence for either cause, not substitute site activation or elapsed time. It MUST leave setup reversal to the authority. The authority's delivered-based remedy is external context.

#### Scenario: Undelivered payer-caused end

- **WHEN** a buyer files a cause=payer claim on a deal whose resource was never available
- **THEN** SCM sends `delivered: false` from its retained availability evidence, not from site activation or elapsed time, and leaves setup's reversal to the authority

### Requirement: Mechanical claims require payee agreement and guards

SCM MUST preserve the signed authority record's ruling basis (payee_filed, payee_signed, operator or adjudicator), and with basis adjudicator the ruling adjudicator's id and key, and MUST NOT infer a ruling from silence or manufacture a mechanical ruling ([`adversarial-design.md`, "Silence never pays, and is not punished as a fault"](../../../../../../docs/guidance/engineering/adversarial-design.md#silence-never-pays-and-is-not-punished-as-a-fault); [`adversarial-design.md`, "A party lies to gain, never to lose"](../../../../../../docs/guidance/engineering/adversarial-design.md#a-party-lies-to-gain-never-to-lose)). It MUST service a ruling's applied effects the same whatever its basis. Its claims and concurrence MUST bind the exact Agreement and fixed end evidence; unsupported mapping or revision MUST report repair required. The authority's mechanical guards and triage policy are external context.

#### Scenario: A payee-signed buyer claim

- **WHEN** a payer files a matching seller-signed claim and the authority's signed record states a ruling with basis `payee_signed`
- **THEN** SCM preserves that basis as recorded and reports it the same whichever party filed

#### Scenario: A repeated mechanical end

- **WHEN** the seller revises a delivery_end after an earlier mechanical delivery_end ruling on the Agreement
- **THEN** the dispute adapter routes the revision to an operator under the same semantic filing identity, allocating no new operation key

#### Scenario: Respondent stays silent

- **WHEN** a claim has neither payee filing nor valid concurrence and the respondent never answers
- **THEN** SCM infers no ruling from the silence, and the case stays pending until a signed authority outcome is observed

#### Scenario: An adjudicator rules a contested claim

- **WHEN** the authority's signed record states a ruling with basis `adjudicator`, naming the adjudicator's id and key
- **THEN** SCM preserves the basis, the id and the key as recorded, and services the ruling's delivery end and effects as it does an operator's

### Requirement: A buyer accepts an authority only on an exact identity match

A buyer MUST accept an option's authority only when its `interface`, `origin`, `account` and `record_key` equal one authority in its list, and its `params` equal that authority's or pass the interface's acceptance check. Where that authority's entry, the buyer's own or one its registry recommends and it accepts, states a `rule_system`, the buyer MUST accept the option only when its `adjudication.rule_system` is the same name, and MUST refuse an option naming another or none, naming both. Where the entry states none, the buyer MUST accept an option whichever rule system it names, or none. A buyer MUST hold an option to these when it selects the option and again on the terms it is about to approve. The entry's `dispute_window_seconds` and `case_hold_max_seconds` are a seller's offer and MUST NOT bear on a buyer's acceptance.

#### Scenario: A seller pairs the real account with its own origin

- **WHEN** an option names an accepted authority's account with a different origin or record key
- **THEN** the buyer refuses the option, naming the mismatched field

#### Scenario: The option names another rule system

- **WHEN** a buyer's entry for an authority states `rule_system = "mechanical-only"` and an option under that authority names `arbiter-first`
- **THEN** the buyer refuses the option, naming both rule systems

#### Scenario: The option names no rule system

- **WHEN** a buyer's entry for an authority states a `rule_system` and an option under that authority names none
- **THEN** the buyer refuses the option, since its cases would take the authority's default

#### Scenario: The buyer states no rule system

- **WHEN** a buyer's entry for an authority states no `rule_system` and an option under that authority names one
- **THEN** the buyer accepts the option's authority, and the rule system is among the terms it is shown

### Requirement: Delivery end is one claim for either party

The dispute adapter MUST map DeliveryEndClaim {kind: delivery_end, ended_at: int Unix seconds, delivered: bool, cause: payee|payer} for either filer. Its concrete schema and signed payload MUST come from the mediation kit's vendored published contract (provenance in `kit/arkhai-mediation/schema/SOURCE.md`). Whether `ended_at` has come is the dispute authority's decision, on its own clock: the adapter MUST NOT refuse a claim because its filer's clock has not reached `ended_at`. Separate seller-end, buyer-end and end-acknowledgement mediation kinds MUST NOT be emitted.

#### Scenario: Buyer files a seller failure

- **WHEN** a seller machine fails without reporting its stop
- **THEN** the buyer may file cause=payee without seller cooperation; an unanswered case stays triaged

#### Scenario: A claimed end is ahead of the filer's clock

- **WHEN** a filer submits a `delivery_end` whose `ended_at` its own clock has not reached
- **THEN** the adapter sends the claim unchanged, and the dispute authority's answer decides it

### Requirement: Filing identities and revised requests are safe across callers

The dispute adapter MUST bind the semantic filing identity to commitment, Agreement authority, cause/end revision and fixed request, and MUST resolve or adopt the equivalent case without a concurrent-writer duplicate. An unresolved original writer MUST remain retryable rather than become a terminal rejection. A `delivery_end` whose claim differs from every `delivery_end` already filed on the Agreement, by either party, MUST be filed at once as a new case under a writer reservation of its own fixed request, and MUST stay pending, not rejected, while the caller's own earlier `delivery_end` filing is of unknown outcome, or once the authority has refused it outright, the deal then repair required. The storefront MUST send a deal's `delivery_end` filings in the order it journaled them, and a later one only once every earlier one is accepted or rejected, reporting it pending until then; for an earlier filing whose writer reservation marketplace 0.4.0's adapter recorded, which names no claim, this order is what keeps a changed claim behind it. A `delivery_end` the authority refuses `400 invalid_request` while the filer's clock is within five minutes of the claimed `ended_at` MUST stay pending, not rejected, since the authority's clock may not have reached that instant; submitted again it MUST be the identical request under the same key. Further from `ended_at` that refusal MUST be a terminal rejection. An identity or revision mapping the adapter cannot prove safe MUST report repair required, not allocate another key or use append as amendment.

#### Scenario: An original filing's result is unknown

- **WHEN** an original filing's submission returns no answer
- **THEN** the filing stays retryable under the same semantic identity and is not recorded as rejected

#### Scenario: An operator and online replay submit one intent

- **WHEN** operator recovery and online replay submit the same semantic filing identity concurrently
- **THEN** both resolve one case, or refuse with repair required if the adapter cannot prove safe adoption

#### Scenario: A changed claim follows a filed one

- **GIVEN** a deal whose dispute authority holds the buyer's accepted `delivery_end(cause=payer)` case, and a later site report proving the seller's failure at an earlier instant
- **WHEN** the storefront's filing step sends the payee's `delivery_end` for that earlier end
- **THEN** it is filed as a new case on the Agreement, not answered repair required, and the deal is listed with that case open

#### Scenario: A changed claim follows an original of unknown outcome from marketplace 0.4.0

- **GIVEN** a deal whose writer reservation marketplace 0.4.0's adapter recorded for the seller's original `delivery_end`, whose outcome is unknown, and the buyer's accepted `delivery_end(cause=payer)` case
- **WHEN** the storefront's filing step runs with the original and a changed claim both journaled, and the original's attempt ends of unknown outcome
- **THEN** the changed claim is not sent and stays pending until the original is answered, and the authority files it after the original

#### Scenario: A changed claim follows an original the authority refused

- **GIVEN** a deal whose seller's original `delivery_end` filing the dispute authority refused outright, the deal listed repair required
- **WHEN** the storefront's filing step sends a changed `delivery_end` claim for the deal
- **THEN** the adapter answers it pending, not rejected and not filed, for as long as the refused claim holds its place before it

#### Scenario: A claim reaches the authority before its clock reaches the claimed end

- **GIVEN** a filer whose clock is ahead of the dispute authority's, and its `delivery_end` refused `400 invalid_request` within five minutes of the claimed end
- **WHEN** the filing is submitted again, the authority's clock having passed the claimed end
- **THEN** the first answer was pending, the second submission carries the same content under the same key, and the authority holds one case with the claimed end as first stated

#### Scenario: A filing is refused away from its claimed end

- **WHEN** the authority refuses a `delivery_end` `400 invalid_request` five minutes or more from the claimed end on the filer's clock
- **THEN** the filing is rejected and is not sent again
