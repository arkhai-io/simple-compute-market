# Deal Lifecycle Specification

## Purpose

Define what happens after commitment: per-part payment events and holds, the agreed lifecycle terms, independent dispute authorities and their cases, end and admission journals, retained evidence, and each role's servicing of them.

## Requirements

### Requirement: Payment events are per part

A payment event MUST be read from the payment authority the committed agreement names, and MUST record what happened to one part of the deal. It MUST carry `negotiation_id`, `commitment_ref`, `part`, `kind`, `actor`, `at`, `amount` where it moves money, `cause`, the `case_ref` of the case that caused it if any, the `extension_ref` an `extend` opened or a `lift` ended, `sequence`, and the authority's record reference. The lifecycle layer MUST treat the commitment reference as opaque.

#### Scenario: A reverse is recorded

- **WHEN** the payments service records a partial `reverse` of a hosted deal's `once` part
- **THEN** the seller's `watch` yields it with the part, the amount, the actor, the authority's sequence number, and its record reference

### Requirement: Disputes are per agreement and separate from payment

A case MUST be filed about an agreement, not a part, with the dispute authority its `adjudication.dispute` names. Dispute events (filed, appended, ruled, closed) MUST carry the case reference and be read from that authority's record, whose sequence is per agreement across its cases and whose entries a party MUST verify against the Agreement's `adjudication.dispute.record_key` before acting on them. A transaction MAY have any number of cases. The payment adapter MUST NOT file or decide cases.

#### Scenario: Two cases on one deal

- **WHEN** a buyer files a case, it is ruled, and later files a second case on the same deal
- **THEN** both cases are recorded against the agreement, each with its own outcome

### Requirement: Only the dispute authority acts on a case

A party's dispute adapter MUST communicate only with the agreement's dispute authority, and MUST only file, append and read. A filing's or append's outcome MUST be the dispute authority's response; it MUST NOT be a payment authority response passed through. A party's adapters MUST NOT send a case's `extend` or `lift` or apply its outcome. Lifecycle events within the deal's terms, such as an entitled stop, MUST be applied by the party directly at the payment authority.

#### Scenario: A filed case requests a reverse

- **WHEN** a buyer files a case requesting a partial reverse
- **THEN** the buyer's dispute adapter sends nothing to the payment authority, and any reverse is recorded with the dispute authority as actor

#### Scenario: The authority cannot complete an extension

- **WHEN** a buyer files a case and the dispute authority's `extend` fails at the payments service or misses the authority's deadline
- **THEN** the buyer receives the dispute authority's own error or pending result, and the buyer half reports no payments-service response as the filing's outcome

### Requirement: An outcome is a list of per-part effects

A ruling's outcome MUST be a list of consequences, each a payment effect on one part (reverse an amount of a payment part, award an amount of a bond, stop a `rate` part at its ruled effective time with stated treatment) or a delivery end at *T*. The storefront MUST send an outcome's delivery end, read through `watch`, to end service. An outcome without a delivery end MUST leave the term running.

#### Scenario: A ruling discounts a deal

- **WHEN** a ruling reverses a quarter of a hosted deal's held `once` payment and has no delivery end
- **THEN** the storefront reads the outcome through `watch`, sends end service no delivery end, and the lease keeps running

### Requirement: Requests are intents or interface requests

A case's requested outcome MUST be either a deal-level intent SCM issues, including delivery_end with either cause filed by either party, or an interface request the dispute adapter built or validated. The dispute adapter MUST map an intent into its interface's request or reject it as unsupported. Generic lifecycle kits MUST NOT contain any interface's request vocabulary, and generic callers MUST NOT compute per-part effects for a case request.

#### Scenario: A seller's failure is filed as an intent

- **WHEN** the seller half issues delivery_end(cause=payee) for a deal
- **THEN** it hands the dispute adapter the deal-level intent, and the adapter maps it into its interface's request

#### Scenario: A buyer requests a refund for an outage

- **WHEN** a buyer files a case requesting a refund of the share of its deal lost to an outage
- **THEN** the dispute adapter builds the interface request, and the buyer half sends it with no per-part amounts of its own

#### Scenario: An interface has no buyer-end request

- **WHEN** a buyer issues `delivery_end(cause=payer)` and the dispute interface defines no such request
- **THEN** the dispute adapter rejects it as unsupported before contacting an authority

### Requirement: Outcome effects are acted on once

The storefront MUST read a ruling's effects from the dispute authority's record by their stable IDs and applied states, and MUST act on each effect at most once, whether the record shows it partly or wholly applied.

#### Scenario: A ruling is read while partly applied

- **WHEN** `watch` yields a ruling with a reverse and a delivery end, of which only the reverse is shown applied, and later the same ruling with both applied
- **THEN** end service receives the delivery end once

### Requirement: Peer messages are hints until the authority confirms them

A peer message (`commit`, `hint`, `end_delivery`) MUST be buyer-to-seller and MUST be kept as evidence. `commit` and `hint` MUST NOT change lifecycle state until a read of the authority confirms what they report.

#### Scenario: A forged hint arrives

- **WHEN** a seller receives a `hint` that the buyer acted, and the authority's record shows no such event
- **THEN** the seller keeps the hint as evidence and continues service unchanged

### Requirement: A buyer's end-delivery request is acted on directly

The storefront MUST act on buyer-authenticated end_delivery at its durable receipt time without an authority read, reject supplied at, and preserve receipt on same-key retry ([`adversarial-design.md`, "A decision about time is made on its authority's clock"](../../../docs/guidance/engineering/adversarial-design.md#a-decision-about-time-is-made-on-its-authoritys-clock); [`adversarial-design.md`, "A recorded instant does not move"](../../../docs/guidance/engineering/adversarial-design.md#a-recorded-instant-does-not-move)). Its signed response MUST state receipt, recorded end and physical progress, not claim queued teardown released. It MUST NOT stop billing; the storefront has no authority to do so for the buyer. Compute deals without adapters MUST allow surrender; outside-settlement stages MUST refuse it.

#### Scenario: A buyer tries to backdate surrender

- **WHEN** a buyer served until noon sends its first end_delivery with at 10:00
- **THEN** the route rejects the supplied field, signs no historical end, and a valid request without at records the storefront's receipt time

#### Scenario: A once-only buyer ends delivery

- **WHEN** the accepted buyer sends `end_delivery` for a committed `once`-only deal
- **THEN** delivery ends without a payment stop or automatic cancellation refund

#### Scenario: A retry finds teardown in progress

- **WHEN** the buyer repeats an acknowledged `end_delivery` while the site is tearing down
- **THEN** the response finds the same recorded end and reports current progress rather than released capacity

### Requirement: The end-delivery acknowledgement is signed by the Agreement's seller

The storefront MUST sign its response to `end_delivery` with the version 3 response signature, `arkhai.market-response-signature.v3`, under the Agreement's `seller` principal, binding the request identity, status, signing time and body, so that the buyer's signed request and that response verify against the Agreement alone. The end-delivery receipt each party keeps MUST hold the request's and the response's records with their exact bodies, and a receipt kept under version 2 MUST remain verifiable.

#### Scenario: A case export carries an acknowledgement

- **WHEN** the buyer exports its end request and the storefront's response
- **THEN** both signatures verify from their records and bodies against the Agreement's buyer and seller principals, and the response binds the storefront's receipt rather than a buyer-asserted historical instant

#### Scenario: A receipt kept before the cutover is verified

- **WHEN** a buyer verifies an end-delivery receipt its end journal kept under version 2
- **THEN** both envelopes verify by their protocol against the Agreement's buyer and seller principals

### Requirement: Adapters translate deal commands into per-part events

A mechanism adapter MUST translate each deal-level command into the events of the parts it affects, and MUST send the authority only per-part events. A part MUST be offered only the events its shape supports; a `once` part has no stop event.

#### Scenario: A buyer tries to stop a once-only deal

- **WHEN** a buyer submits an early end on a hosted deal whose only part is `once`
- **THEN** the outcome is `rejected`, naming the part shape, and no authority is contacted

#### Scenario: A reverse names a part

- **WHEN** a seller submits `reverse` of an amount on a hosted deal
- **THEN** the adapter sends one `reverse` event naming the `once` part and that amount

### Requirement: Payment adapters send only entitled stops

The payment-adapter protocol MUST send a stop only under a stop entry the mandate states for that account, and a reverse only under the reverse authority. It MUST NOT assume an implicit rule about whose favour an action serves, waive a payer's notice, release held money early, or carry an exceptional-end event kind or field. Unsupported contract capabilities MUST reject before I/O; they MUST NOT invent an entitlement or dispute. SCM MUST leave case effects to the authority's own entries.

#### Scenario: A stop has no entry

- **WHEN** the adapter is asked to send a stop for which the mandate states no entry for the sender
- **THEN** it rejects before I/O rather than sending it or changing a priced entitlement

### Requirement: A settlement option states price, settlement and lifecycle

A settlement option MUST state its `price` (`asset`, `rates`; absent on a rateless option) and `settlement` (a `schema` naming the mechanism, its parameters flat beside it, none named `schema`), and MAY state a `lifecycle` carrying adjudication (version, dispute, dispute_window_seconds, case_hold_max_seconds and an optional rule_system), early_termination (version, payer/payee entitlements with notice_seconds/settles_through, term-end settles_through, premature_stop_penalty), `delivery_deadline_seconds` and reserved bond.

#### Scenario: A lifecycle option is encoded

- **WHEN** a seller publishes an Arkhai payments option with a one-day dispute window and a payer entitlement
- **THEN** the option carries `price`, `settlement` and `lifecycle` as three objects, `settlement.schema` names the mechanism with its parameters beside it, and `lifecycle` holds the adjudication and early_termination terms

### Requirement: The delivery deadline is the availability term the clause sets within the site's ceiling

`delivery_deadline_seconds` MUST be a positive integer: the seconds after the later of the commitment instant and the Agreement start within which the resource is available to the buyer, as the storefront's durable `available` record. A compute option whose mechanism has a lifecycle adapter MUST carry the deadline its settlement clause configures, which the seller's deal-servicing journal files non-delivery at, never above the delivery deadline its site's pool resolves; where the clause configures none, it MUST carry the pool's value; with neither, it MUST omit the term. The site's activation deadline is the seller's capacity safeguard, recorded from the site's own commit, and is not the buyer's deadline. A default buyer MUST refuse such an option without the term, unless explicitly opted out.

#### Scenario: A default buyer meets an option without a deadline

- **WHEN** a default buyer is offered a compute Arkhai payments option with no `delivery_deadline_seconds`
- **THEN** it refuses the option unless its operator has explicitly opted out

#### Scenario: A clause promises less than the site's ceiling

- **WHEN** a seller's clause configures 1200 seconds for a pool that resolves 1800
- **THEN** the option carries 1200 seconds, and the seller's journal files non-delivery at 1200 seconds after the later of the commitment instant and the Agreement start

### Requirement: An option without a lifecycle adapter makes no delivery promise

An option whose mechanism has no lifecycle adapter MUST carry no `lifecycle`, and so no deadline term; its lease takes the site's own capacity safeguard, and the buyer MUST be shown that the option makes no delivery promise. The shared codec MUST decode `lifecycle` as Agreement bytes and option identity, and no settlement mechanism's model MAY own its keys.

#### Scenario: An Alkahest compute option is shown

- **WHEN** a buyer is shown a VM listing's Alkahest option
- **THEN** the option carries no `lifecycle`, and the buyer is shown that it makes no delivery promise

### Requirement: Lifecycle terms are part of the selected option

The shared codec MUST own optional lifecycle terms beside price and schema-owned settlement parameters. The canonical option ID MUST include price, settlement and lifecycle, omitting lifecycle when absent. Compute delivery deadlines MUST follow the settlement clause's configured deadline, never above the delivery deadline the site's pool resolves, else the pool's value where the clause configures none, and MUST follow default buyer acceptance; bond MUST remain reserved until supported.

#### Scenario: A term changes the option ID

- **WHEN** a seller changes an option's dispute window and republishes
- **THEN** the option has a new option ID

#### Scenario: The delivery deadline is the site's

- **WHEN** a compute storefront publishes an option for a pool whose resolved `delivery_deadline_seconds` is 1800 and whose clause configures none
- **THEN** the option's `lifecycle.delivery_deadline_seconds` is 1800, and the site's activation deadline for a deal on it is 1800 seconds after the later of the site's commit and the Agreement start, which follows the deal's approval
- **AND** a clause configuring 3600 for the same pool yields an option carrying 1800, and a pool that resolves none yields an option carrying its clause's configured deadline, or, where the clause configures none, an option without the term, which the default buyer refuses

### Requirement: The adjudication term names the dispute authority

`adjudication.dispute` MUST carry the authority's `interface` and that interface's fields: `origin`, `account`, `record_key`, and interface-owned `params`.

#### Scenario: The same interface at another origin

- **WHEN** two sellers' options name `arkhai.mediation.v1` authorities with different origins and accounts
- **THEN** they are different dispute authorities, and each option's mandate authorizes only its own authority's account

### Requirement: Builders emit terms only where they bind

An option builder MUST emit `adjudication` on every option whose mechanism has a lifecycle adapter, and MUST emit `early_termination` only when some part of the option can be stopped. Options whose mechanism has no lifecycle adapter MUST carry no lifecycle terms.

#### Scenario: A hosted once option is built

- **WHEN** a storefront builds an `arkhai.payments.v1` option with a single `once` part
- **THEN** the option carries `adjudication` and no `early_termination`

#### Scenario: An Alkahest option is built

- **WHEN** a storefront builds an Alkahest option with any arbiter it supports today
- **THEN** the option carries no lifecycle terms, and its release condition keeps its existing service terms

### Requirement: Malformed terms are refused

An unknown `version`, initiator key, or `settles_through` value, a `dispute` whose interface has no adapter, or a `dispute` authority that does not advertise the option's payment mechanism, MUST make a builder refuse to emit the option and a buyer refuse to select it. A buyer MUST refuse an option whose dispute authority matches none of the authorities it accepts. Empty `entitlements`, and `early_termination` on an option with no stoppable part, MUST be refused at publication.

#### Scenario: A buyer meets an authority it has not accepted

- **WHEN** a listing's option names an `arkhai.mediation.v1` authority whose account matches none of the buyer's accepted authorities
- **THEN** the buyer does not select that option and reports the unaccepted authority

#### Scenario: An authority does not serve the payment mechanism

- **WHEN** a seller configures an option whose dispute authority does not advertise the option's payment mechanism
- **THEN** publication refuses the option, naming the authority and the mechanism

### Requirement: Dispute timing terms are bounded

`case_hold_max_seconds` MUST be a nonnegative integer or `null`. A `dispute_window_seconds` or `case_hold_max_seconds` below the dispute authority's advertised minimum MUST be refused at publication and by the buyer. On a compute option, `dispute_window_seconds` MUST be at least `delivery_deadline_seconds` plus the authority's minimum window, so no `once` part pays out before non-delivery can be established and filed on; publication and the buyer MUST refuse an option failing this.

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

### Requirement: Term values agree with the Agreement and the seller's budget

The deal's horizon is the Agreement's `duration_seconds`; `early_termination` MUST NOT carry a maximum term of its own, and every rate part's `end` MUST be `start_utc + duration_seconds`. Seller servicing-budget diagnostics MUST NOT introduce another notice or publication/acceptance refusal. `exposure_seconds` and `stop+exposure` MUST be rejected as retired codec values.

#### Scenario: Reserve is below the servicing budget

- **WHEN** a storefront polls every 290 seconds with a 60-second teardown budget and the seller chooses a 300-second reserve
- **THEN** it warns about the budget without inventing a paid tail or stopping lifecycle loops

#### Scenario: The horizon is the Agreement's

- **WHEN** two buyers accept the same recurring option at different starts
- **THEN** each Agreement carries its own `duration_seconds`, each mandate's rate part ends at its own `start_utc + duration_seconds`, and both Agreements carry the same option with the same ID

### Requirement: Entitlements are the stop authorities

The adapter MUST derive entitled stop entries and the option's dispute authority on stoppable parts. Only the dispute authority MAY use its entry for outcomes. Seller stop entries MUST exist only for entitlements, such as spot's notice entry. No early_termination MUST mean no entitled stop entries. Builders MUST refuse terms their mechanism cannot realize, including unsupported seller-funded bonds.

#### Scenario: An on-demand option is derived

- **WHEN** an option's `early_termination` has a `payer` entitlement only
- **THEN** the payer and dispute authority have the derived stop entries, the seller holds no stop entry, and the mandate does not enforce that the seller will not preempt; that is enforced by the premature-stop penalty and a buyer's case over held money

### Requirement: Each party has one priced stop notice

The adapter MUST carry each party's entitlement `notice_seconds` unchanged into its stop-authority entry beside `partialPeriod`. It MUST NOT add another tail. The dispute authority's notice MUST be zero and its stop entry MUST use partialPeriod chosen, requiring event-supplied treatment.

#### Scenario: A payer's notice is zero

- **WHEN** the selected payer entitlement has zero notice
- **THEN** its mandate stop authority has zero notice regardless of the seller's polling or teardown budget

### Requirement: Term ends carry their own partial-period treatment

The sole term-end carrier MUST be early_termination.settles_through, distinct from entitlements. The adapter MUST map it to rate end.partialPeriod through the stop-authority mapping. Compute presets MUST use last_boundary/returned, and a term end MAY be offered only under a treatment the composition's servicing declaration lists. No mechanism-specific field MAY duplicate it.

#### Scenario: A rate end is not a billing boundary

- **WHEN** activation starts rate billing after the Agreement start and the absolute term end falls within a billing period
- **THEN** the compute preset's `end.partialPeriod` is returned, so billing ends at the last boundary without running past the agreed maximum
- **AND** publication and acceptance refuse that preset where the servicing declaration does not list `returned`

### Requirement: The dispute window sets the earliest payout

Each payment adapter MUST derive holds under which each amount a part holds pays out no earlier than the part's end plus `adjudication.dispute_window_seconds`, a window no shorter than the authority's advertised minimum. A prepaid `once` part MUST end at the Agreement term end, a setup once part at Agreement start (effectively clamped to approval if later), a rate part at its stop or term end. SCM MUST NOT refuse a filing for being after the window; that is the authority's policy.

#### Scenario: A window shorter than the authority's minimum

- **WHEN** a seller configures a one-hour dispute window for an authority advertising a one-day minimum
- **THEN** publication refuses the option

#### Scenario: A once deal's hold is derived

- **WHEN** a hosted mandate is derived for a deal whose term ends at 13:00 with a one-day window
- **THEN** its `once` part has `end` 13:00 and hold `{afterStop: P1D}`, so it pays out no earlier than 13:00 the next day

#### Scenario: A setup part ends at the term start

- **WHEN** a deal with a setup `once` part and a one-day dispute window is approved at or after its Agreement start
- **THEN** setup pays out no earlier than one day after approval, independently of the maximum running term
- **AND** a buyer's stop before activation does not return it, and the seller's self-penalty for non-delivery does

#### Scenario: A buyer files after the window

- **WHEN** a buyer files a case after the window while another case holds the deal's `once` part
- **THEN** the buyer half sends the filing to the dispute authority and reports the authority's answer

### Requirement: Protection is what the authority reports

The halves MUST report a filing's per-part protection as the dispute authority states it, and MUST treat a part as protected by a case only while the payment authority's record shows that case's open extension on it.

#### Scenario: Payout wins against the extension

- **WHEN** a buyer files a case moments before a `once` hold pays out, and the dispute authority answers that the part is `not_held` because it paid out
- **THEN** the buyer half reports `accepted` with the case reference and the part `not_held`, paid out

#### Scenario: A held part shows its extension

- **WHEN** the authority answers that a part is `held` with an extension ref
- **THEN** the seller's `read` shows that open extension on the part, and `list` shows the deal with an open extension

### Requirement: A filing's outcome is the authority's answer

A `dispute` MUST be `accepted` with the case reference and each part's status, `held` with its extension ref or `not_held` with the authority's reason (paid out or reversed), once the authority has answered for every part. It MUST be `rejected` only when the dispute authority refuses the filing, and otherwise `pending` or `unknown` until the case is read.

#### Scenario: Parts differ

- **WHEN** a case is filed on a deal with two `once` parts, one still held and one already paid out
- **THEN** filing returns `accepted` with the first part `held` with its ref and the second `not_held`, paid out

#### Scenario: A part was wholly reversed

- **WHEN** a case is filed after an earlier ruling reversed a `once` part in full
- **THEN** filing returns `accepted` with that part `not_held`, reversed, and does not wait for an extension on it

### Requirement: A late case moves no paid-out money

SCM MUST permit late filings and report the authority's answer without promising recovery of paid-out money. It MUST send a recorded delivery end to end service even when the authority reports no money held; it MUST NOT compute or apply a financial remedy.

#### Scenario: A late case ends delivery

- **WHEN** a buyer files a case after the `once` hold has paid out, and it is ruled with a delivery end
- **THEN** filing returned `accepted` with every part `not_held`, the storefront ends delivery through end service, and no payment effect is applied

### Requirement: Open extensions are observed per ref

`read` and `watch` MUST report each open extension on a part by its `ref` and case, and MUST show a part held while any extension on it is open. A `lift` MUST close only the extension its `ref` names in SCM's view.

#### Scenario: Two cases overlap

- **WHEN** case A and case B each hold a deal's `once` part, and A's `lift` is recorded after B's `extend`
- **THEN** `read` shows B's extension still open and the part still held

### Requirement: Case holds are capped by terms

Mandate derivation MUST carry `case_hold_max_seconds` into each part's maximum extension, `null` when the term is `null`.

#### Scenario: A bounded case hold is derived

- **WHEN** a hosted mandate is derived from an option with `case_hold_max_seconds: 604800`
- **THEN** each part's `maxHoldExtension` is 604800 seconds

#### Scenario: An unbounded case hold is derived

- **WHEN** a hosted mandate is derived from an option with `case_hold_max_seconds: null`
- **THEN** each part's `maxHoldExtension` is `null`

### Requirement: Only the dispute authority extends and lifts

Every derived mandate MUST authorize `extend` and `lift` for the agreement's dispute authority only, the account its `adjudication.dispute` names.

#### Scenario: A mandate's extend authorities are derived

- **WHEN** a hosted mandate is derived for a deal
- **THEN** its `extend` authorities list only the dispute authority's account, and neither the payer nor the payee

### Requirement: Respondent discovery is durable

The mediation adapter MUST consume authenticated GET /respondent?after=<cursor>&limit=n and preserve cases, next_after and has_more. SCM MUST journal respondent answers before advancing its discovery cursor, independently of deal watch. Foreign commitments MUST be skipped without local repair rows; temporarily unresolved local commitments MUST retry fairly without blocking discovery.

#### Scenario: A seller restarts before answering

- **WHEN** polling found a case but the storefront restarts before its append is acknowledged
- **THEN** restart retries its journaled answer with the same key, without losing the case

### Requirement: SCM signs matching claims or contests them

The storefront MUST compare ended_at, delivered and cause with durable available/end records. A payer claim MUST match the selected buyer end, not a superseded request. It MUST append SignedDeliveryEndClaim concurrence for a match, and contesting items otherwise, as payee account mandate.to. An append MUST contain items or concurrence. Dead or non-SCM respondents MUST remain triage cases, never a safety dependency.

#### Scenario: A cooperative seller agrees

- **WHEN** a buyer files cause=payee and the seller's durable records match the exact claim
- **THEN** the storefront signs and appends concurrence; mismatched facts instead receive contesting evidence

### Requirement: Receipts embed reusable signed claims

For selected buyer surrender, end_delivery MUST embed SignedDeliveryEndClaim(cause=payer, delivered=true) at durable receipt time, signed by Agreement.seller through its dispute adapter. An earlier selected end MUST suppress the claim and automatic payer filing. Same-key retry MUST preserve claim/proof while surrender stays selected. The buyer MUST verify/retain it and MAY later file Filing.concurrence. It MUST NOT claim the receipt attests earlier time ([`adversarial-design.md`, "A signed record is its signer's claim"](../../../docs/guidance/engineering/adversarial-design.md#a-signed-record-is-its-signers-claim)).

#### Scenario: Payments is unreachable

- **WHEN** end_delivery returns its signed claim while the buyer's own stop is pending
- **THEN** the buyer can file receipt concurrence for the mechanical rule without a later seller response, and still reports separate stop/case progress

### Requirement: Case appends follow interface authorization

Either party MAY append evidence to its open case, repeatedly, through its half of the lifecycle interface; only the payee MAY append concurrence; a closed case takes no append, and evidence that arrives after closure is a new case the authority nets against the first. A dispute adapter MUST follow its interface's append authorization with operation-derived idempotency keys. SCM's mediation respondent MUST send items or concurrence as mandate.to and preserve the record's actor attribution. A counterparty case surfaced through watch MUST journal the seller's answer by case_ref; the dispute cursor MUST wait for that answer or confirmed closure. Authority-side append policy is external context.

#### Scenario: The seller answers a buyer's case

- **WHEN** a buyer's case on a hosted deal appears in the seller's `watch`
- **THEN** the seller appends the buyer's signed message the agreement rests on and its received peer messages from its evidence store, and the dispute record shows them under the seller

#### Scenario: The storefront crashes before appending

- **WHEN** the storefront sees a buyer's case and restarts before its append is acknowledged
- **THEN** after restart it appends with the same idempotency key, and the record shows the seller's items once

#### Scenario: The claimant adds evidence

- **WHEN** a payee claimant appends a second evidence item to its open case
- **THEN** the record shows both submissions under the payee, in order

#### Scenario: The buyer answers the respondent's contest

- **WHEN** the seller, as respondent, appends contesting evidence to a buyer's open case and the buyer then appends the site-signed `lease_ended` report it retrieved after filing
- **THEN** the record shows both under their actors, in order, and the person ruling sees the exchange in one case rather than a second case opened to rebut

### Requirement: An append to a closed case is skipped

When the authority confirms a case closed before the seller's journaled append lands, the journal MUST record the append as skipped for a closed case, keep the local evidence, and let observation continue. An append acknowledged before closure MUST keep its acknowledgement.

#### Scenario: A case is filed and closed while the storefront is down

- **WHEN** a buyer's case is filed, ruled and closed while the storefront is down
- **THEN** after restart the seller's append is journaled as skipped for a closed case, the evidence stays in the store, and the ruling is still acted on

#### Scenario: The case closes during the append

- **WHEN** an append was acknowledged and the case then closes before the journal records the acknowledgement
- **THEN** a retry with the same idempotency key returns the original acknowledgement, and the journal records the append done

### Requirement: Filing is not a delivery ruling

Filing a case MUST NOT itself change delivery; only a verified ruling's delivery end MAY do so. A seller's exceptional end MUST end delivery through the seller's own journaled attributed end, not by awaiting a ruling.

#### Scenario: A filing is not ruled

- **WHEN** a buyer's case remains in triage without a ruling
- **THEN** filing alone changes neither the lease nor payment state in SCM

### Requirement: A seller's exceptional end is a dispute filing

The seller half MUST atomically journal delivery_end {ended_at, delivered, cause: payee} with its delivery end and file through the dispute adapter. It MUST send no stop/reverse for the claim. delivered MUST reflect durable availability, false for never-delivered or past-deadline failure. Future ended_at MUST refuse; unknown results MUST resolve by stable key. Payments MUST gain no claim vocabulary.

#### Scenario: An administrator ends a once-only deal

- **WHEN** the seller administrator issues delivery_end(cause=payee) for a hosted once-only deal
- **THEN** end service records the attributed delivery end and the dispute adapter files delivery_end(cause=payee) with a stable key; the seller sends no reverse, and delivery does not await the ruling

#### Scenario: Setup returns by delivery, not by time

- **WHEN** one deal with a setup part clamped to approval ends unentitled before its resource was ever available, and another after it was available
- **THEN** the seller half files the first with `delivered: false` and the second with `delivered: true`, from durable availability whatever share of the term has passed, and sends no reverse of setup for either

#### Scenario: Hardware fails on a spot deal

- **WHEN** the seller's hardware fails on a rate deal whose seller holds a notice entry
- **THEN** the seller files delivery_end(cause=payee) as its emergency exit and sends no stop or reverse, and the payments service receives no cause or exceptional-end field

#### Scenario: An unsupported claim is triaged

- **WHEN** the dispute adapter cannot map the Agreement or the claim onto its interface's revision
- **THEN** the seller half reports repair required and sends no stop or reverse in place of the filing

### Requirement: Delivery end is one claim for either party

The dispute adapter MUST map DeliveryEndClaim {kind: delivery_end, ended_at: int Unix seconds, delivered: bool, cause: payee|payer} for either filer. Its concrete schema and signed payload MUST come from the mediation kit's vendored published contract (provenance in `kit/arkhai-mediation/schema/SOURCE.md`). Whether `ended_at` has come is the dispute authority's decision, on its own clock: the adapter MUST NOT refuse a claim because its filer's clock has not reached `ended_at`. Separate seller-end, buyer-end and end-acknowledgement mediation kinds MUST NOT be emitted.

#### Scenario: Buyer files a seller failure

- **WHEN** a seller machine fails without reporting its stop
- **THEN** the buyer may file cause=payee without seller cooperation; an unanswered case stays triaged

#### Scenario: A claimed end is ahead of the filer's clock

- **WHEN** a filer submits a `delivery_end` whose `ended_at` its own clock has not reached
- **THEN** the adapter sends the claim unchanged, and the dispute authority's answer decides it

### Requirement: Concurrence binds the exact Agreement and claim

SignedDeliveryEndClaim MUST contain agreement (JCS SHA-256 hex equal to mandate.deal), claim, signer Identity and SignatureProof. Valid concurrence MUST have JCS-equal case claim, signer equal to Agreement.seller and a verified proof. Filing.concurrence and Append.concurrence MUST use this contract-owned model; invalid concurrence MUST remain evidence for an operator.

#### Scenario: A signature covers another claim

- **WHEN** a buyer presents a valid seller signature over a different ended_at or Agreement
- **THEN** it is not concurrence and the case stays with an operator

### Requirement: Claim signing uses the canonical identity frame

Signing MUST use kit/identity frame_fields(["arkhai.mediation.delivery-end-claim.v1", agreement, signer.scheme, signer.identifier, str(ended_at), "true"|"false", cause]). ed25519 MUST sign those bytes; eip191 MUST personal_sign them. Clients MUST use the vendored vectors for both schemes, not a locally invented frame.

#### Scenario: Both seller identity schemes sign

- **WHEN** the same claim is signed by ed25519 and eip191 seller identities
- **THEN** each signature verifies against its mediation vector and only its Agreement seller principal

### Requirement: Mechanical claims require payee agreement and guards

SCM MUST preserve the signed authority record's ruling basis (payee_filed, payee_signed, operator or adjudicator), and with basis adjudicator the ruling adjudicator's id and key, and MUST NOT infer a ruling from silence or manufacture a mechanical ruling ([`adversarial-design.md`, "Silence never pays, and is not punished as a fault"](../../../docs/guidance/engineering/adversarial-design.md#silence-never-pays-and-is-not-punished-as-a-fault); [`adversarial-design.md`, "A party lies to gain, never to lose"](../../../docs/guidance/engineering/adversarial-design.md#a-party-lies-to-gain-never-to-lose)). It MUST service a ruling's applied effects the same whatever its basis. Its claims and concurrence MUST bind the exact Agreement and fixed end evidence; unsupported mapping or revision MUST report repair required. The authority's mechanical guards and triage policy are external context.

#### Scenario: A payee-signed buyer claim

- **WHEN** a payer files a matching seller-signed claim and the authority's signed record states a ruling with basis `payee_signed`
- **THEN** SCM preserves that basis as recorded and reports it the same whichever party filed

#### Scenario: A repeated mechanical end

- **WHEN** the seller revises a delivery_end after an earlier mechanical delivery_end ruling on the Agreement
- **THEN** the dispute adapter files the changed claim as a new case under a writer reservation of its own fixed request, whatever rule system the Agreement names, and SCM services the ruling the authority records, whichever basis it states

#### Scenario: Respondent stays silent

- **WHEN** a claim has neither payee filing nor valid concurrence and the respondent never answers
- **THEN** SCM infers no ruling from the silence, and the case stays pending until a signed authority outcome is observed

#### Scenario: An adjudicator rules a contested claim

- **WHEN** the authority's signed record states a ruling with basis `adjudicator`, naming the adjudicator's id and key
- **THEN** SCM preserves the basis, the id and the key as recorded, and services the ruling's delivery end and effects as it does an operator's

### Requirement: Payee-caused ends return held unserved value

For cause=payee, SCM MUST file the fixed delivery-end claim and evidence with the Agreement's authority, preserve its signed outcome and forward any delivery end to end service. The filer MUST NOT compute or apply stops, unserved-share reversals or penalties; those remedies belong to the external authority.

#### Scenario: The seller files its failure

- **WHEN** the payee files delivery_end(cause=payee)
- **THEN** the seller half files the fixed claim and evidence, computes and sends no stop, reversal or penalty, and forwards to end service any delivery end the signed outcome carries

### Requirement: Setup returns by delivered for either cause

SCM MUST encode setup's once end at Agreement start and send delivered from retained availability/end evidence for either cause, not substitute site activation or elapsed time. It MUST leave setup reversal to the authority. The authority's delivered-based remedy is external context.

#### Scenario: Undelivered payer-caused end

- **WHEN** a buyer files a cause=payer claim on a deal whose resource was never available
- **THEN** SCM sends `delivered: false` from its retained availability evidence, not from site activation or elapsed time, and leaves setup's reversal to the authority

### Requirement: Payer-caused ends preserve priced stop terms

For cause=payer, SCM MUST retain accepted terms, stop outcomes and the receipt-backed claim so the authority can resolve priced notice and treatment. It MUST NOT waive notice, backdate a payment stop or compute a net remedy ([`adversarial-design.md`, "A recorded instant does not move"](../../../docs/guidance/engineering/adversarial-design.md#a-recorded-instant-does-not-move)). SCM MUST report the authority's result separately from surrender; rate-stop execution belongs to the rate adapter, not the once-only adapter.

#### Scenario: A receipt-backed end preserves notice

- **WHEN** a receipt-backed payer claim is filed before its payer notice has elapsed
- **THEN** SCM files it with the accepted notice and stop terms unchanged, backdates no payment stop, and reports the authority's result apart from the surrender

### Requirement: Premature-stop penalties consume only held earnings

SCM MUST carry the accepted premature_stop_penalty and fixed claim to the dispute authority without computing a monetary delta. It MUST preserve the signed aggregate penalty answer rather than invent a per-part decomposition, and MUST NOT promise recovery beyond held money. Bond award MUST remain reserved for hosted bonds. The authority's held-earnings cap and mandate-order allocation are external context.

#### Scenario: Held earnings cap the penalty

- **WHEN** an unentitled end carries a 2400 minor-unit penalty and only 900 of earned amounts remain held after refunds
- **THEN** SCM files the claim carrying the accepted 2400 term, computes no monetary delta, and preserves the authority's signed aggregate penalty answer without a per-part decomposition or a promise of more than held money

### Requirement: Premature-stop penalty is an option term

The codec MUST include early_termination.premature_stop_penalty in Agreement bytes and option identity as a nonnegative integer amount in the option asset's minor units, encoded as a canonical decimal string. Absent or zero MUST mean none; negative, fractional or noncanonical amounts MUST refuse publication and acceptance.

#### Scenario: The seller changes the penalty

- **WHEN** a seller changes the premature-stop penalty and republishes
- **THEN** the option identity changes and the accepted Agreement's penalty remains fixed

### Requirement: The seller files ends its terms do not entitle

An unentitled site withdrawal or failed/never-started delivery MUST journal `delivery_end(cause=payee)` for dispute-adapter filing at actual end. Never-delivered timing MUST follow "Never-delivered correction has a fixed non-future basis". A correlated end MUST adopt its controller's classification/filing, not a second fault. A later superseded source MUST remain evidence without a new filing; an established earlier failure MUST remain correctable.

#### Scenario: A withdrawal is reported late

- **WHEN** a site reports at 16:01 that service ended at 14:00
- **THEN** the seller journals delivery_end(cause=payee) and files it with the dispute authority, sending no stop or reverse

#### Scenario: An entitled end needs no filing

- **WHEN** verified buyer stop, terms end or ruling causes admission refusal
- **THEN** that refusal creates no seller-failure filing

### Requirement: Never-delivered correction has a fixed non-future basis

End service MUST fix the accepted Agreement start as the basis with never-delivered evidence, including a pre-start failure recorded after that start. If accepted start is ahead, it MUST journal now but file at that start with at equal to start. It MUST NOT future-date the filing, recompute on retry, or resume delivery ([`adversarial-design.md`, "A recorded instant does not move"](../../../docs/guidance/engineering/adversarial-design.md#a-recorded-instant-does-not-move)).

#### Scenario: Failure precedes accepted start

- **WHEN** a seller failure is observed at 09:00 for an accepted 10:00 start
- **THEN** end and filing intent are recorded atomically at 09:00, the filing waits until 10:00 with at 10:00, and restart preserves the same key without delivery

### Requirement: Non-delivery is established at the delivery deadline

Non-delivery MUST be established when `available` is not durably recorded by the earlier of the Agreement's term end and `delivery_deadline_seconds` after the later of the commitment instant and `start_utc`, whether or not the term continues and whatever the site's activation phase. End service MUST then refuse a new billing start; a `start` the payment authority accepted before the deadline MUST stand as history, remedied by the seller's `delivery_end` filing, not a local reversal.

#### Scenario: The term ends before the deadline

- **WHEN** an Agreement's term ends before its delivery deadline and `available` was never recorded
- **THEN** non-delivery is established at the term end

### Requirement: Cause classification is owned by end service

End service MUST classify verified evidence as lawful (entitled stop, term end/exhaustion, ruling, surrender), seller failure (unentitled withdrawal, provisioning or start failure, activation lapse, established non-delivery) or pending, and correlate site reports with their controllers. It MUST follow evidence and entitlements, never event kind or arrival order; admission refusal or a later stop MUST NOT erase earlier non-delivery or alone create a penalty. Physical work MUST NOT wait for it.

Each compute domain's payment watch MUST classify every verified payment final stop it records, once-only deals' included, through one compute-family classifier bound to the deal's accepted entitlements and the Agreement's end: a payer or payee stop is an entitled stop when the deal entitles that party, an authority stop is a ruling, a `terms` stop effective at or after the Agreement's end is the term end and one effective before it is exhaustion, and any other cause or an unentitled party's stop stays pending. A payment stop recorded earlier with a pending classification MUST be resolved through the pending-correction resolution once the watch next reads it and the classifier classifies it.

#### Scenario: Delivery deadline passes without availability

- **WHEN** the accepted delivery deadline passes without durable available evidence
- **THEN** end service classifies the end as seller non-delivery established at the deadline, refuses a new billing start, and journals the seller's `delivery_end(cause=payee)` filing

#### Scenario: A site report confirms a lawful end

- **WHEN** a site report is correlated to an already recorded lawful authority end
- **THEN** end service retains both evidence sources without inventing seller fault

#### Scenario: The seller activates after the delivery deadline inside a long term

- **WHEN** a thirty-day deal with `delivery_deadline_seconds` 1800 is approved at 12:00 and the resource is not available to the buyer at 12:30
- **THEN** end service classifies the end as seller non-delivery at 12:30, not a lawful end, and the seller half files `delivery_end` with that basis although the term continues

#### Scenario: The site activates in time but the buyer cannot use the resource by the deadline

- **WHEN** the site activates the lease at 12:29 against a 12:30 deadline and the storefront records `available` only after 12:30, or never
- **THEN** the deal is seller non-delivery, established at 12:30, and the seller half files `delivery_end(cause=payee)` — the Agreement start, the never-delivered basis; a `begin_billing` not yet sent is refused and no new rate part starts; the site's activation is a capacity fact the lifecycle does not treat as delivery

#### Scenario: Billing started seconds before the deadline and availability failed

- **WHEN** the payment authority accepts the payee's `start` at 12:29:58 against a 12:30 deadline and the storefront crashes before recording `available`, recovering at 12:40
- **THEN** the accepted start stands as history and is not refused after the fact; the deal is seller non-delivery, established at 12:30, access is never granted, the resource is ended through end service, and the seller half files `delivery_end(cause=payee)` with the Agreement start as its never-delivered basis, sending no stop or reverse of its own

#### Scenario: Billing ran for many periods before the deadline and availability failed

- **WHEN** a spot deal with a one-minute period, no setup charge and no penalty is approved at 12:00 with a 12:30 deadline, billing starts at 12:01, the storefront crashes before `available` and recovers at 12:40
- **THEN** the seller half files `delivery_end(cause=payee)` with `delivered: false` and the Agreement start as its basis, and sends no reverse for the thirty-nine completed periods, whose return is the dispute authority's ruling

#### Scenario: The buyer's stop discharges a later seller failure's filing

- **GIVEN** a delivered on-demand deal whose buyer's stop the watch recorded and classified as an entitled stop
- **WHEN** provisioning later reports the resource failed during its teardown
- **THEN** the failure is recorded under the buyer's earlier classified end and no `delivery_end(cause=payee)` filing is journaled

#### Scenario: Funds running out is told from the term end

- **WHEN** the watch records a `terms` stop effective one period before the Agreement's end, and on another deal one effective at the Agreement's end
- **THEN** the first is classified exhaustion and the second the term end, both lawful

#### Scenario: An earlier pending payment stop is resolved

- **GIVEN** a once-only deal whose payment term end was recorded with a pending classification by an earlier release
- **WHEN** the watch next reads that stop
- **THEN** the pending slot is resolved as the term end, without changing the recorded end

### Requirement: Pending correction resolves in the same journal

record_end MUST atomically retain any pending-classification slot beside the end. resolve_correction(source_ref, expected_revision, evidence, classification, filing_intent?, controlling_source_ref?) MUST atomically discharge it, adopt a verified controlling source's filing, or journal the fixed-basis filing in that journal, without changing the original request's source identity, instant, actor, cause, source or evidence. Where it resolves a request against a verified controlling source the stored request does not yet name, it MUST record that controlling source on the stored request in the same transaction as its classification, so the request is that end's evidence and never selected as an end of its own; a repeated resolution naming the same controlling source and classification MUST be admitted without change, and one naming another controlling source MUST be refused. Stale revisions MUST retry without a synthetic end or second journal. Physical work MUST NOT await classification.

#### Scenario: Evidence arrives after a pending end

- **WHEN** later verified evidence resolves an end's pending classification as seller failure
- **THEN** the same journal atomically resolves the slot and records its fixed-basis filing without repeating physical work

#### Scenario: An echo at the same instant as the stop it echoes

- **GIVEN** an unconfirmed-funding end recorded at 12:15 with its classification pending
- **WHEN** the watch records the payment authority's stop effective at 12:15, and the pending end is resolved as its echo
- **THEN** the stored request names the stop as its controlling end, its attribution is unchanged, and the deal's selected end is the stop, though the local end's source identity sorts first

### Requirement: Revised cases carry their prior rulings

A `delivery_end` that revises an earlier one on the same Agreement MUST be filed as a case of its own, carrying nothing that names the case it revises; the dispute authority identifies the revised case from its own record, as the latest earlier `delivery_end` case on the Agreement in the order it accepted them. SCM MUST rely on the dispute authority to rule a payee-endorsed revision ending no later than the revised claim mechanically, after every earlier case on the Agreement has closed or applied its effects, and to net it against the effects earlier cases applied, the premature-stop penalty taken at most once per Agreement; any other revision is an operator's. SCM MUST record the delivery end a revision's ruling applies as it records any ruling's, and MUST NOT compute or send a remedy of its own.

#### Scenario: A revision follows a ruling

- **GIVEN** a seller's `delivery_end` filing ruled with a stop at its claimed end and the premature-stop penalty
- **WHEN** the storefront files the payee's revision to an earlier end and the authority rules it
- **THEN** the storefront records the ruling's earlier delivery end, classified as a ruling, and sends no stop or reverse of its own
- **AND** the ruling reverses only the earnings between the two ends and takes no second penalty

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

### Requirement: Delivery-end filings survive a crash

End service MUST journal a required delivery_end filing with its final request and stable operation key. The dispute adapter MUST resolve an unknown result by that key before replay and MUST NOT file twice; absent sufficient evidence it MUST report repair required.

#### Scenario: Replay after restart

- **WHEN** the storefront restarts with an unacknowledged delivery_end filing
- **THEN** it resolves the same operation key at the dispute authority before retrying and files no second case

### Requirement: Lifecycle commands have defined outcomes

`submit` MUST take a command `{negotiation_id, kind, operation_key, at, payload}`, never an event. Its outcome MUST be `accepted` with the counterpart's records, `rejected` with its reason, `pending`, or `unknown`; a `dispute`'s outcome is the dispute authority's. An `unknown` outcome MUST be resolved by `read` ([`adversarial-design.md`, "An unknown outcome is neither success nor failure"](../../../docs/guidance/engineering/adversarial-design.md#an-unknown-outcome-is-neither-success-nor-failure)). Each part event's idempotency key MUST derive from the operation key; a retry with the same key and different content MUST be rejected locally ([`adversarial-design.md`, "A retry is the same request"](../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)).

#### Scenario: A reverse's response is lost

- **WHEN** a seller's `reverse` times out in transport
- **THEN** the outcome is `unknown`, and a retry with the same operation key returns the one recorded reversal

#### Scenario: A retry changes content

- **WHEN** a command is retried with the same operation key and a different `at`
- **THEN** it is rejected without contacting the authority

### Requirement: Dispute writes are idempotent

A `dispute` and an `append` MUST carry stable idempotency keys, so a retry returns the one case or item recorded ([`adversarial-design.md`, "A retry is the same request"](../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)). Delivery-end filings MUST use the semantic identity and original-writer reservation; other filings and appends MUST derive keys from the command's operation key. Caller keys MUST still reject changed command content.

#### Scenario: A filing's response is lost

- **WHEN** a buyer's `dispute` times out in transport and is retried with the same operation key
- **THEN** the dispute authority returns the one case it recorded, and no second case or extension exists

### Requirement: The buyer half hides the mechanism

On VM and bare-metal deals the buyer half MUST offer `submit` and `read(negotiation_id)` without the caller branching on mechanism. `read` MUST return the deal's lifecycle state, each part's open extensions, its authority events and its cases where an adapter exists, and MUST return the storefront's delivery progress and obtained signed site reports independently.

#### Scenario: A buyer reads a deal with no lifecycle adapter

- **WHEN** a buyer reads an Alkahest deal through the buyer half
- **THEN** the authority view is `rejected`, naming the mechanism, and the storefront delivery view still returns recorded end progress and any obtained site-signed reports

### Requirement: A read without an adapter still shows delivery

When the mechanism has no adapter the buyer half's `read` MUST return the authority view explicitly `rejected`, naming the mechanism, without suppressing the delivery view or inventing authority state.

#### Scenario: An Alkahest deal is read

- **WHEN** the buyer reads a deal whose mechanism has no lifecycle adapter
- **THEN** the authority view is `rejected` naming the mechanism, and delivery progress and site reports are returned

### Requirement: The seller half lists deals

The seller half MUST offer `submit`, `read`, `list`, and `watch`. `list` MUST return bounded pages with a continuation token and each deal's negotiation ID, commitment reference, domain, mechanism, entitlements, lifecycle state, current deadline, open-extension flag and open cases. Once-only deals MUST run from verified commitment until delivery ends. Rejected required filings MUST remain terminal, set repair required, expose every filing outcome in read/list and MUST NOT auto-resubmit.

A deal with a recorded end MUST be listed `ended` only when its resource is proven released, every payment part has a verified stop or end at the payment authority, every `delivery_end` filing its end journal holds has been accepted by the dispute authority, and, when it names a dispute authority, a verified read of that authority has been saved and shows no case open; otherwise it MUST be listed `ending`, with `ending` naming each outstanding condition from a closed list — `release_pending`, `payment_running`, `case_open`, `case_unobserved`, `filing_unanswered` — whose text the lifecycle contracts carry. `filing_unanswered` MUST name a journaled `delivery_end` filing that is unsent, waiting for the Agreement's start, or of pending or unknown outcome; a rejected filing shows repair required instead. The report of open deals a storefront cannot service MUST apply the same rule. A dispute authority's first-page refusal of a record read that it also gives a reader who is no party — for `arkhai.mediation.v1`, `404 invalid_request`, its answer for an Agreement no party has filed on — MUST be read as a saved read showing no case, by the seller's and the buyer's reads alike. That read is not verified: it holds only on the premise, which the published contract gives no way to check, that the reader's credential authenticates the Agreement's party, so under a credential authenticating another account a deal MAY be listed `ended` while a case is open. A case opened after a deal was listed `ended` MUST return it to `ending`. The client shipped with the storefront MUST read every deal shape the list serves; a client released earlier is not owed reading it.

#### Scenario: A rejected filing is visible after restart

- **WHEN** the authority rejects a required seller filing and servicing restarts
- **THEN** the rejection remains visible under repair required, every filing outcome is returned, and the refused filing is not sent again

#### Scenario: A seller lists its deals

- **WHEN** a seller with no committed deals calls `list`
- **THEN** it receives an empty page, not an error

#### Scenario: Listed lifecycle states are explicit

- **WHEN** a deal is returned by `list`
- **THEN** its lifecycle state is unstarted, running, ending, ended or repair required

#### Scenario: A released deal whose rate still bills is ending

- **GIVEN** a rate deal whose buyer ended delivery at the storefront and whose resource is proven released, while the buyer's stop has not reached the payment authority
- **WHEN** the seller lists its deals
- **THEN** the deal is `ending` with `ending` naming `payment_running`, never `ended`

#### Scenario: A released deal whose dispute authority was never observed is ending

- **GIVEN** a deal naming a dispute authority, whose resource is proven released and whose payment needs no further stop, while no verified read of the dispute authority has been saved
- **WHEN** the seller lists its deals
- **THEN** the deal is `ending` with `ending` naming `case_unobserved`, never `ended`
- **AND** once a verified read showing no open case is saved, it is `ended` with no `ending`

#### Scenario: A deal nobody filed on is observed with no case

- **GIVEN** a deal naming a dispute authority that holds no record of its Agreement, because no party has filed, whose resource is proven released and whose payment needs no further stop
- **WHEN** servicing reads the authority with the seller's credential, which authenticates the Agreement's payee, and the authority answers the first record page `404 invalid_request`
- **THEN** a view showing no case is saved, the seller's and the buyer's reads of the deal carry an accepted dispute outcome, and the seller lists the deal `ended` with no `ending`
- **AND** once a party files, the next read shows the case and the deal is `ending` with `case_open`

#### Scenario: Several conditions are outstanding

- **WHEN** a deal's resource is still tearing down and a case is open
- **THEN** it is `ending` with `ending` naming `release_pending` and `case_open`
- **AND** once both clear and every part has stopped, it is `ended` with no `ending`

#### Scenario: A filing waits for the Agreement's start

- **GIVEN** a once-only deal ended as a seller failure before its Agreement's start, with nothing dispatched, whose `delivery_end` filing waits for that start, and a saved read of its dispute authority showing no case
- **WHEN** the seller lists its deals before the start
- **THEN** the deal is `ending` with `ending` naming `filing_unanswered`, never `ended`
- **AND** once the filing is accepted and its case closes, the deal is `ended`

#### Scenario: A filing's answer was lost

- **GIVEN** a released deal whose `delivery_end` filing was sent and whose answer was lost
- **WHEN** the seller lists its deals
- **THEN** the deal is `ending` with `ending` naming `filing_unanswered` until the filing's outcome is resolved under its operation key

### Requirement: Adapters resolve per mechanism and arbiter

Payment adapters MUST resolve through the domain's role table by negotiation ID and the Agreement's mechanism, not through the conditional-escrow port. Within a mechanism they MUST resolve by arbiter, and by oracle or oracle schema for oracle-backed arbiters.

#### Scenario: A mechanism has no adapter for a command

- **WHEN** a party submits a kind the deal's adapter does not support
- **THEN** the outcome is `rejected` with a reason naming the unsupported kind, and no authority is contacted

### Requirement: Dispute adapters resolve by dispute interface

Dispute adapters MUST resolve through a dispute adapter table the domain composition fills, keyed by `adjudication.dispute.interface`. The lifecycle kits MUST receive both adapter tables injected and MUST NOT import a payment or dispute kit, and a dispute kit MUST NOT name a payment mechanism. An interface with no adapter MUST be `rejected` before any request. Advertised compatibility MUST be checked only before commitment, never on a committed deal's commands.

#### Scenario: A deal names an interface with no adapter

- **WHEN** a party files a dispute on a deal whose `adjudication.dispute.interface` has no entry in the dispute adapter table
- **THEN** the outcome is `rejected`, naming the interface, and no authority is contacted

### Requirement: Dispute authorities are named per deal

The Agreement's `adjudication.dispute` MUST be the only source of a committed deal's dispute authority. A role's credential for an authority MUST be bound by the authority's identity (`interface`, `origin`, `account`, `record_key`), independently of preference. Changing preferences, registry recommendations or advertisements MUST NOT affect accepted deals. A running deal whose authority has no bound credential MUST be shown as repair required in `list`.

#### Scenario: A seller stops offering an authority

- **WHEN** a seller marks an authority not offered while a deal under it is running
- **THEN** new options do not name it, and the running deal's `watch` and appends still reach it with the credential bound to its identity

#### Scenario: An authority's credential is missing

- **WHEN** a running deal's authority has no bound credential
- **THEN** `list` shows the deal as repair required

### Requirement: A role's authorities are its entries and its registry's recommendations

A role's authorities MUST be its own `[[Dispute]]` entries in preference order, followed by the authorities its registry's descriptor recommends where `use_registry_dispute_authorities` is true, which it is by default for a storefront and not for a buyer. Each authority MUST carry a copy of its advertisement, which publication and buyer checks read.

#### Scenario: A buyer uses its registry's recommendation

- **WHEN** a buyer with no `[[Dispute]]` entries and `use_registry_dispute_authorities = true` selects from a registry whose descriptor recommends one authority
- **THEN** it accepts options naming exactly that authority and refuses others

#### Scenario: A buyer has configured no authority

- **WHEN** a buyer with no `[[Dispute]]` entries and the default setting selects from a registry that recommends an authority
- **THEN** it refuses every hosted option, and the diagnostic says to list an authority or set `use_registry_dispute_authorities = true`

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

### Requirement: With no authorities, no hosted options

With no authorities, a storefront MUST publish no hosted option and a buyer MUST accept none, and each MUST report it at startup.

#### Scenario: No authority is available

- **WHEN** a storefront has no `[[Dispute]]` entries and its registry recommends none
- **THEN** it publishes no hosted option and reports why at startup

### Requirement: Lifecycle servicing is composed by the compute domains

The VM and bare-metal roles MUST compose the buyer half, the seller half, both evidence stores and `watch`. API-credit roles MUST compose the authority list they need to check options at publication, selection and the mandate check, and are not required to compose the halves, the evidence stores or `watch`.

#### Scenario: An API-credit storefront publishes a hosted option

- **WHEN** an API-credit storefront publishes an `arkhai.payments.v1` option
- **THEN** the option carries `adjudication` checked against the storefront's authority list, and the storefront runs no lifecycle loop

### Requirement: Watch replays from a durable cursor per record

`watch(negotiation_id)` MUST yield the current state, then each later event and deadline change, ordered within each record only. It MUST keep one durable cursor per record per deal: the payment authority's transaction sequence and the dispute record's agreement sequence. A restart MUST resume each record from its cursor, surfacing cases filed while the storefront was down.

#### Scenario: The storefront restarts mid-deal

- **WHEN** the storefront restarts after the authority recorded a reversal it had not yet acted on
- **THEN** `watch` yields that reversal again and its effect is recorded once

#### Scenario: A delivery-only ruling arrives during a restart

- **WHEN** a ruling with a delivery end and no payment effect is recorded while the storefront is down
- **THEN** after restart `watch` yields it from the dispute cursor, end service ends delivery, and the payment cursor is unchanged

#### Scenario: A discount needs no physical effect

- **WHEN** `watch` yields a ruling whose only effect is a partial reverse
- **THEN** both cursors advance without an end-service request

#### Scenario: A case's extension is observed

- **WHEN** `watch` yields a seller's own filed case, an append to it, and its `extend`
- **THEN** both cursors advance without an end-service request or an append

### Requirement: A watch cursor advances after its effect is journaled

A `watch` cursor MUST advance only after the event's effect is journaled: by end service for a delivery end, and as the seller's append for a case the counterparty filed. An event with no effect MUST advance its cursor at once.

#### Scenario: A buyer's case arrives

- **WHEN** `watch` yields a case the buyer filed
- **THEN** the dispute cursor advances only after the seller's append is journaled

### Requirement: Lifecycle routes are authenticated per role

VM and bare-metal storefronts MUST expose seller `submit/read/list` under the administrator-principal contract and buyer `commit/hint/end_delivery` under the negotiation's buyer principal, keyed by negotiation ID with signed responses. Buyer authority commands MUST NOT be relayed. For a committed `arkhai.payments.v1` deal, each compute storefront's admin interrupt MUST carry out the command the seller half's classification gives its kind ("Administrator interruption explicitly classifies its cause"): the notice stop for a preemption under the accepted payee entitlement, the journaled delivery_end filing for a failure.

#### Scenario: Another principal sends commit

- **WHEN** a principal other than the negotiation's buyer sends `commit` for it
- **THEN** the storefront rejects it without reading the authority

#### Scenario: The admin interrupt route uses an entitlement

- **WHEN** an administrator interrupts with kind preemption a spot deal whose accepted option grants the payee a stop entitlement
- **THEN** the route submits the notice stop through the seller half and delivery follows the authority's effective stop, without a self-penalty filing

#### Scenario: The admin interrupt route ends a hosted deal

- **WHEN** an administrator interrupts a hosted deal with only `once` parts through either compute storefront's admin route, naming no kind or kind failure
- **THEN** the route journals an attributed delivery end and delivery_end(cause=payee) filing through the seller half; end service drives the lease without awaiting a ruling

#### Scenario: Another principal ends delivery

- **WHEN** a principal other than the accepted negotiation's buyer sends `end_delivery`
- **THEN** the storefront rejects it without making a final request or contacting the site

### Requirement: End service keeps the earliest final request

End service MUST take attributed final requests from watched authority stops, dispute delivery rulings, verified site end reports and local delivery decisions, including buyer surrender, an unconfirmed funded instant past its pool's bound, and terminal settlement, which reaches it through the one terminal-settlement step both compute domains compose. It MUST retain the earliest T among the requests that echo no other: a request classified as an echo of a recorded end, naming it as its controlling end, is evidence of that end and MUST NOT be selected as the deal's end, whatever its instant. Local decisions MUST NOT claim payment completion; money moves only at the payment authority.

#### Scenario: A buyer tears down bare metal

- **WHEN** a bare-metal buyer sends `end_delivery` through the storefront
- **THEN** end service terminates the lease with the buyer as actor, the request is kept as evidence, and no payment command is sent

#### Scenario: A VM buyer ends delivery

- **WHEN** a VM buyer sends `end_delivery`
- **THEN** end service terminates the lease with the buyer as actor and the storefront's signed response acknowledges the end at that time

#### Scenario: An echo names an earlier instant than the end it echoes

- **WHEN** end service has recorded a deal's missed delivery deadline at 12:00 with its filing, and a site report of the same lease's activation lapse, timed on a clock behind the storefront's, names 11:59
- **THEN** the report is retained as an echo of the missed deadline, the deal's end stays 12:00 with cause `non_delivery`, and no second filing is journaled

#### Scenario: An authority stop read late governs an unconfirmed-funding end

- **WHEN** end service has recorded an unconfirmed-funding end at 12:15, and the watch later records the payment authority's `terms` stop at 12:00
- **THEN** the deal's end becomes 12:00, both requests remain, and teardown already begun is not restarted

### Requirement: The recorded end retains cause and source

End service MUST durably keep final requests with stable source identities, actors, causes, instants and evidence references, including superseded requests and echoes, and MUST expose the attribution of the request it keeps as the deal's end, the earliest that echoes no other, and physical progress through lifecycle reads. Earlier evidence received after teardown begins MUST NOT resurrect delivery or duplicate physical effects; financial correction MUST use the dispute authority, not a storefront financial-end record.

#### Scenario: A site reports an earlier end late

- **WHEN** a site report for 12:00 arrives after a 12:10 local end has already begun teardown
- **THEN** the recorded earliest end becomes 12:00 with the site's cause, both source records remain, teardown is not restarted, and any required `delivery_end(cause=payee)` filing is journaled

#### Scenario: Two causes have the same instant

- **WHEN** two final requests name the same earliest instant
- **THEN** both source records remain and replay selects the same attribution without changing the end instant

#### Scenario: An echo shares its controlling end's instant

- **WHEN** a site's release-failure report echoes its activation-lapse report at the same instant, and the failure's source identity sorts first
- **THEN** both source records remain and the lifecycle read attributes the end to the lapse

### Requirement: Site end reports are kept and returned to the buyer

The storefront MUST authenticate a `lease_ended` report against the reservation's configured site peer, deduplicate by event identity, retain the exact signed bytes, and submit a final request with its instant and cause. The buyer-authenticated lifecycle read MUST return those bytes and proof verbatim beside end-service attribution and physical progress ([`adversarial-design.md`, "Evidence is kept as the exact bytes received, apart from current state"](../../../docs/guidance/engineering/adversarial-design.md#evidence-is-kept-as-the-exact-bytes-received-apart-from-current-state); [`adversarial-design.md`, "The party a record protects keeps it"](../../../docs/guidance/engineering/adversarial-design.md#the-party-a-record-protects-keeps-it)).

#### Scenario: A report is pushed twice and then read

- **WHEN** the site retries a signed report after losing its acknowledgement
- **THEN** the storefront records one source request and the buyer reads the site's original signed bytes, not a storefront reconstruction

#### Scenario: A push is lost

- **WHEN** the storefront's next lease read recovers a signed `lease_ended` report it has not received
- **THEN** it keeps and acts on that report as it would the authenticated push

#### Scenario: The site reports release failure

- **WHEN** a valid report records an intended end and `release_failed`
- **THEN** the end is recorded with that cause, but status still reports incomplete physical recovery and listings do not reopen

### Requirement: Site end reports are recoverable and not authority records

A `lease_ended` report whose push was missed MUST be recoverable from the authenticated lease read. Site reports MUST NOT be treated as payment authority records or proof of capacity return.

#### Scenario: A report is not a stop

- **WHEN** the storefront holds a site-signed `lease_ended` report for a hosted deal
- **THEN** it sends no payment command because of the report alone, and capacity stays unavailable until the release guard allows it

### Requirement: End service terminates or truncates, and journals each effect

When *T* is now or past, end service MUST terminate the lease; otherwise it MUST truncate it to *T* at one-second precision or finer. Each effect MUST be journaled with a stable operation identity and retried under that identity until done. A shortfall in the seller's servicing budget at runtime MUST only warn and MUST NOT stop the lifecycle loops.

#### Scenario: A stop arrives after its effective time

- **WHEN** end service receives a stop whose time has passed
- **THEN** it terminates the lease rather than truncating it to a past time

### Requirement: The earliest final request governs delivery admission

End service MUST record a deal's earliest final request whether or not a lease exists. Delivery start, including reconciliation's, MUST be ordered against it as against refund intent: a deal whose end has arrived MUST NOT start delivery, a lease started later MUST end no later than it, and fulfillment already dispatched MUST be adopted and terminated. A deal ended before any resource was dispatched MUST complete with no teardown pending.

#### Scenario: A ruling ends delivery before the lease exists

- **WHEN** a ruling with a delivery end of now arrives for a committed VM deal that has not been provisioned
- **THEN** no delivery starts, reconciliation does not start it later, and end service records the deal ended with nothing to tear down

#### Scenario: The end overlaps delivery start

- **WHEN** a final request arrives while provisioning for the same deal is dispatched
- **THEN** the dispatched fulfillment is adopted and terminated, and the lease ends no later than the request's *T*

#### Scenario: The storefront restarts between the end and provisioning

- **WHEN** the storefront restarts after recording a final request for an unprovisioned deal
- **THEN** after restart the deal still does not start delivery

### Requirement: Billing-start intent and evidence have one owner

End service MUST expose begin_billing(operation_key, activated_delivery_ref) and journal its key/evidence before I/O. Delivery MUST retain only an intent reference. The versioned secret-free `DeliveryEvidence` passed as that reference MUST bind the negotiation, commitment, reservation and fulfillment identities, a nested `ActivatedDeliveryRef` carrying the site activation record reference and instant, and the validated ready-evidence reference and digest. Activation MUST precede rate start; unknown effects MUST resolve by read/same-key retry before disclosure.

#### Scenario: A once-only delivery activates

- **WHEN** validated activation evidence reaches the once-only payment adapter through end service
- **THEN** billing start is a no-op and the delivery record retains only the end-service intent reference

#### Scenario: Billing start lacks activation evidence

- **WHEN** `begin_billing` receives `DeliveryEvidence` with no `ActivatedDeliveryRef`
- **THEN** end service refuses before any authority call and journals no billing intent

### Requirement: Delivery phases use a shared evidence-gated protocol

The foundation MUST define reserve, commit, dispatch, activate, start and disclose phases. Current Alkahest MUST compose explicit no-financial-action after typed/versioned selected-stage evidence validation and local admission; missing adapter entries MUST NOT imply allow. Foundation MUST own the neutral acknowledgement binding/verifier in kit/deal-lifecycle for buyer and double consumers, without servicing dependency.

#### Scenario: Alkahest has no rate operation

- **WHEN** current Alkahest authorizes a protected delivery transition
- **THEN** explicit evidence validation and local admission precede allow, with no fabricated billing start

### Requirement: Admission shares the end-service transaction and revision

End service MUST provide `admit(negotiation_id, phase, expected_revision) → admitted | ended(T) | awaiting_observation, revision` using the caller's storefront database session. A durable revision/CAS MUST order reservation, dispatch, activation and credential authorization against end recording. Stale revisions MUST retry admission without authorizing effects ([`adversarial-design.md`, "A write is conditioned on the state it read"](../../../docs/guidance/engineering/adversarial-design.md#a-write-is-conditioned-on-the-state-it-read)). `awaiting_observation` is the answer while a missed delivery deadline waits for a payment observation ("Neutral delivery decisions delegate payment interpretation"); it MUST admit no phase, record nothing and leave the revision unchanged, and an authorization answered under it MUST NOT allow.

#### Scenario: A credential authorization races an end

- **WHEN** an end is recorded after a delivery worker reads the revision but before it authorizes credentials
- **THEN** its stale admission fails and the worker retries against the recorded end, including after restart

#### Scenario: A missed deadline awaits a payment observation

- **GIVEN** a deal that is not once-only, past its delivery deadline, with no payment observation made at or after the deadline
- **WHEN** a delivery worker asks admission for any phase
- **THEN** admission answers `awaiting_observation` at the unchanged revision, and the worker authorizes no effect and leaves the deal where it is

### Requirement: End recording and required filing are one operation

End service MUST provide `record_end(final_request, filing_intent? | pending_classification?)`, atomically journaling the final request and any required delivery_end filing in the caller's storefront transaction. An earlier buyer, terms or ruling end MUST NOT cause a seller self-penalty merely because admission is refused.

#### Scenario: A crash separates recording from payment submission

- **WHEN** the storefront crashes after `record_end` commits but before submitting its required filing
- **THEN** restart replays the same intent under its stable operation key; neither half is lost

### Requirement: Evidence is keyed by negotiation

A party MUST keep evidence as exact bytes in a store separate from replay state, keyed by negotiation ID ([`adversarial-design.md`, "Evidence is kept as the exact bytes received, apart from current state"](../../../docs/guidance/engineering/adversarial-design.md#evidence-is-kept-as-the-exact-bytes-received-apart-from-current-state)). The commitment reference MUST be recorded once known, and a superseded commitment MUST be kept and marked superseded. The buyer's store MUST be the buyer-side lifecycle kit's, under a root the buyer composition passes beside the buyer profile, and the kit MUST NOT depend on core buyer; the storefront's MUST be the servicing kit's.

#### Scenario: Replay state is pruned

- **WHEN** authenticated replay state for an accepted negotiation is pruned
- **THEN** the acceptance envelope remains in the evidence store with its exact bytes

#### Scenario: The seller's availability record is weighed, not conclusive

- **WHEN** a seller's storefront recorded `available` before the delivery deadline and the buyer's case carries its kept observation that nothing was reachable
- **THEN** the buyer's display names the seller's record as the seller's assertion and the buyer's observation as its own, the case enters human triage with both, and neither alone decides it

### Requirement: Each party keeps its commitment envelopes and authority records

The buyer MUST keep the seller's signed acceptance as its signed record and exact body before committing. The seller MUST keep the buyer's signed message the agreement rests on: the buyer's opening or counteroffer the seller accepted, or the buyer's acceptance of a seller counter; an administrative acceptance MUST be kept with its administrator as author ([`adversarial-design.md`, "The party a record protects keeps it"](../../../docs/guidance/engineering/adversarial-design.md#the-party-a-record-protects-keeps-it)).

#### Scenario: A buyer accepts

- **WHEN** a buyer verifies the seller's signed acceptance
- **THEN** it stores the acceptance's signed record and exact body before committing

#### Scenario: The seller accepts the buyer's opening

- **WHEN** a seller accepts a buyer's opening offer with no counter
- **THEN** the seller's store keeps the buyer's signed opening request as its signed record with its exact bytes

#### Scenario: An administrator accepts

- **WHEN** an administrator accepts a negotiation on the seller's behalf
- **THEN** the store keeps the buyer's signed message the acceptance answered and records the administrator as the accepting author

### Requirement: End service's records are retained as evidence

Both parties MUST keep the peer messages they sent or received, including the signed end-delivery acknowledgement, the authority records they receive and the site-signed end reports they obtain.

End service's final requests and effect journal MUST be retained under the same rule as the commitment envelopes, and site reports MUST be kept as evidence rather than authority records.

#### Scenario: The journal outlives the deal

- **WHEN** a deal's evidence is retained
- **THEN** its final requests and effect journal are retained with it

### Requirement: Envelopes are captured at the signed transport boundary

Each party MUST capture its commitment envelopes through an injected envelope-capture seam at the signed transport boundary, which carries the message's signed record, its exact body and the verification context to the party's evidence store before commitment. A storefront MUST receive the request's and the response's records from the admission that authenticated the request, not by reading the request beside it.

#### Scenario: The buyer's transport verifies an acceptance

- **WHEN** the buyer's signed transport verifies the seller's acceptance and returns its parsed payload
- **THEN** the seam has already passed the signed record, exact body and verification context to the buyer's store

#### Scenario: A storefront keeps the buyer's signed opening

- **WHEN** a storefront answers a buyer's `negotiate_new` that its admission core authenticated
- **THEN** its evidence store holds the buyer request's record and exact body as the admission handed them over, and no header

### Requirement: Evidence outlives the deal and its cases

For a deal with `adjudication` and a lifecycle adapter, records MUST be kept until the Agreement's `dispute_window_seconds` after the latest of the deal's delivery end and physical recovery, the last payout of every part as the party observes it, and the close of every case on the deal. An accepted negotiation never committed MUST be kept for the same window after its acceptance expires.

#### Scenario: A long deal passes the window

- **WHEN** a running deal's last authority event is older than the dispute window
- **THEN** its evidence records are kept

#### Scenario: A case stays open

- **WHEN** a case on an ended deal remains unresolved past the window
- **THEN** its evidence records are kept until the window after its resolution

#### Scenario: A ruling ends a deal early and a case follows

- **WHEN** a ruling ends a hosted `once` deal mid-term, and the buyer files a case contesting its amount while the remaining payment is still held
- **THEN** both parties still hold their commitment envelopes and authority records, since the last payout has not happened

### Requirement: Pruning observes payouts first

The storefront MUST observe payouts and case closes through `watch`; the buyer MUST prune only through a command that reads each deal first.

#### Scenario: A buyer prunes

- **WHEN** a buyer runs the prune command
- **THEN** it reads each deal before deleting any of its records, and deletes nothing for a deal it cannot read

### Requirement: Evidence without lifecycle terms is kept

Records of a deal with no lifecycle terms or no adapter MUST be kept until a pruning path for them is specified.

#### Scenario: An Alkahest deal's envelopes are kept

- **WHEN** a VM deal settled through Alkahest, or an accepted Alkahest negotiation never committed, is older than any dispute window
- **THEN** its captured envelopes remain, and no prune deletes them

### Requirement: A dispute is one case payload

A dispute MUST be one exportable case: commitment reference, exact Agreement, terms, claim, requested outcome and ordered evidence. Hosted cases MUST carry that Agreement for verification against mandate deal hash regardless of deposit. Each evidence item MUST carry kind, producer, time, digest and exact original bytes or the authority's signed record.

#### Scenario: Neither party deposited an Agreement attachment

- **WHEN** a buyer files a hosted case and neither party attached the Agreement at payments
- **THEN** the adapter sends the exact Agreement in the case for verification against the committed mandate's deal hash, without requiring seller cooperation or an attachment

#### Scenario: A buyer files a dispute

- **WHEN** a buyer files a dispute through the buyer half
- **THEN** the case payload is built from its evidence store, and each item carries the exact bytes it received

### Requirement: Refund is a reverse command; reconciliation finds unreported commitments

A VM or bare-metal seller's refund of a hosted payment MUST be a `reverse` command through the seller half. The reconciliation pass MUST remain and find commitments a buyer never reported.

#### Scenario: A buyer never sends commit

- **WHEN** a buyer approves a mandate and never sends `commit`
- **THEN** the reconciliation pass finds the commitment and the seller serves or reverses it

### Requirement: Compute readiness progresses without buyer polling

For a committed VM or bare-metal deal, seller servicing MUST adopt the existing
fulfillment's validated active delivery and durably record availability without
a buyer calling a fulfillment status or access route. Adoption MUST preserve
selected-site and resource identity, source-evidence validation, deadlines and
end-service admission. It MUST NOT dispatch another fulfillment.

#### Scenario: The buyer disconnects after commit

- **WHEN** the selected site's existing fulfillment becomes active before the delivery deadline after an accepted commitment
- **THEN** seller servicing records availability and the buyer's signed lifecycle read reports delivery progress without a legacy fulfillment read
- **AND** repeated servicing preserves one fulfillment and the recorded availability instant

#### Scenario: Readiness observation fails

- **WHEN** the site cannot return or validate its active result during servicing
- **THEN** availability remains unproved and later servicing retries the same fulfillment
- **AND** recovery of site end reports and physical teardown remains independently runnable

#### Scenario: A final end precedes adoption

- **WHEN** an end or delivery deadline already refuses disclosure when the active result is observed
- **THEN** servicing does not mark the resource available or disclose access
- **AND** the existing fulfillment follows the ordinary physical end path

### Requirement: Mediation case recovery preserves protection outcomes

Recovery of an existing mediation case MUST distinguish accepted case protection
from pending protection. An accepted answer MUST match the requested case,
Agreement and transaction; a pending answer MUST match the requested case.
Neither outcome alone replaces verified signed filing evidence or authorizes a
duplicate filing.

#### Scenario: Accepted case recovery

- **WHEN** an existing delivery-end filing is recovered and the authority returns an accepted case envelope
- **THEN** recovery verifies its bindings and adopts the original signed filing without creating another case

#### Scenario: Protection is still pending

- **WHEN** the authority reports pending protection for the requested case
- **THEN** recovery remains pending and sends no duplicate filing

#### Scenario: Response names another case or deal

- **WHEN** a case answer names a different case, Agreement or transaction
- **THEN** recovery rejects the response without adopting evidence or sending another filing

### Requirement: Started-period treatment is a committed and declared payment term

The codec MUST map `settles_through` values `started_period`, `last_boundary`, `stop` to payments `partialPeriod` values `charged`, `returned`, `prorated` respectively. Publication and buyer acceptance MUST refuse a value the composition's servicing declaration does not list. SCM MUST NOT replace an entitled stop's committed treatment with a storefront refund; a seller's exceptional end is a dispute filing.

#### Scenario: A treatment is not declared

- **WHEN** a spot option names payee `last_boundary` but the composition's servicing declaration lists only `charged`
- **THEN** publication and acceptance refuse it, naming the undeclared treatment
- **AND** the same option publishes under a declaration listing `charged` and `returned`

#### Scenario: Stop authorities use one notice

- **WHEN** an entitlement has `notice_seconds: 0` and `settles_through: started_period`
- **THEN** its stop entry has zero notice and charged treatment, with no exposure tail

### Requirement: Seller notice uses lifecycle submit and authority-hosted stop
The seller half MUST admit a negotiation-keyed notice command only under the accepted payee entitlement. It MUST use the lifecycle submit command contract, submit stop immediately through the payment adapter, and return authority status rather than claim a locally scheduled payment end.

#### Scenario: A seller preempts an accepted spot deal
- **GIVEN** an authenticated seller and an accepted payee notice entitlement
- **WHEN** the seller submits notice with a stable operation key
- **THEN** the seller half preserves the command identity without a correction obligation
- **AND** the adapter submits explicit affected-part stops to the payment authority
- **AND** read/list expose the verified pending stop and its effective time

#### Scenario: The notice response is lost
- **WHEN** the authority accepted stop but its response was lost
- **THEN** lifecycle reports unknown and resolves by read or identical-key retry
- **AND** no local due-time payment-stop task is created

#### Scenario: A buyer stops earlier during notice
- **GIVEN** a seller pending stop and an earlier authority-recorded buyer stop
- **WHEN** lifecycle reads the authority
- **THEN** it exposes the earlier effective stop for end service
- **AND** a repeated seller command cannot postpone that stop

#### Scenario: On-demand cannot be dressed as preemption
- **GIVEN** an accepted option without payee entitlement
- **WHEN** the seller submits notice
- **THEN** the command is refused before sending a payment event
- **AND** the response identifies delivery_end as the dispute-filing path for a seller-caused failure

### Requirement: Compute operator preemption delegates through the typed lifecycle client
Both compute storefront operator CLIs MUST provide deals preempt by negotiation ID, using the storefront client's lifecycle submission of a notice, with seller authentication. The command MUST preserve its operation key and optional at and display the authority's status and effective time without claiming a local timestamp is authoritative.

#### Scenario: An operator requests a future stop
- **WHEN** the operator invokes deals preempt with negotiation ID, operation key and at
- **THEN** the CLI delegates the same command through lifecycle submit
- **AND** displays pending, unknown or accepted authority state without bypassing notice

### Requirement: Administrator interruption explicitly classifies its cause
An administrator interruption MUST distinguish `interruption_kind=preemption` from `interruption_kind=failure`, and the classification from kind to command MUST live in `kit/deal-servicing`'s seller half, which every compute storefront's interrupt route calls rather than classifying in a domain. Preemption MUST delegate the existing notice admission and journaled stop, requiring the accepted payee entitlement. Failure MUST end delivery and file delivery_end for both spot and on-demand, without a local rate-part payout remedy. An omitted kind MUST refuse for rate deals; once-only deals retain failure as their compatibility default. The free-text administrator reason remains required for hosted interruptions, and the seller half MUST record the administrator and reason under the operation's key, refusing a same-key retry that changes either.

#### Scenario: A lawful administrator preemption
- **GIVEN** the accepted option grants a payee entitlement
- **WHEN** an administrator interrupts with kind preemption
- **THEN** it delegates notice through the same lifecycle submit and operation journal
- **AND** it waits for the effective authority stop before ending delivery

#### Scenario: Failure is independent of spot permission
- **GIVEN** a spot or on-demand deal
- **WHEN** an administrator interrupts with kind failure and a hardware-failure reason
- **THEN** delivery ends and delivery_end is filed under the existing seller-failure path
- **AND** no automatic rate-part reverse or self-penalty is attempted

#### Scenario: Missing classification cannot guess a rate deal's cause
- **WHEN** a rate interruption omits its kind or an unentitled deal requests preemption
- **THEN** the request refuses before any notice, physical end or filing

#### Scenario: A retry changes the administrator's reason
- **GIVEN** an interruption accepted under an operation key
- **WHEN** the same key is sent again with a different reason
- **THEN** the seller half refuses it, keeping the first attribution

### Requirement: Canonical rate buyer end preserves service during notice
The buyer half MUST normally submit rate stop at the payment authority and send hint, allowing delivery until effective stop reaches end service through watch. It MUST reserve end_delivery for explicit immediate surrender or the unreachable-payment-authority delivery_end(cause=payer) case path. Immediate surrender MUST disclose that paid notice may outlast service. Both compute domains MUST expose this end as their canonical `end` verb, registered from the buyer half's shared command, with `--end-now-regardless` selecting immediate surrender.

#### Scenario: A payer has nonzero notice
- **GIVEN** an accepted rate option with payer notice 300 seconds
- **WHEN** the buyer invokes normal end and stop is accepted pending
- **THEN** the buyer sends hint, not end_delivery, and service continues until the effective authority stop
- **AND** losing the hint does not cancel or postpone that stop

#### Scenario: The buyer explicitly gives up remaining notice service
- **WHEN** the buyer chooses end-now-regardless
- **THEN** the buyer half submits stop and sends end_delivery with the immediate-surrender disclosure

#### Scenario: The payment authority cannot be reached
- **WHEN** the buyer invokes end but payment stop is unknown or unavailable
- **THEN** the buyer follows buyer-orchestration's “The buyer's end is backed by its own stop or a case”, including its foundation-owned outage recovery rather than a rate-specific duplicate

### Requirement: The buyer's watchdog bounds detection only while it runs
The buyer half MUST provide a watchdog for a rate deal: a probe loop that the buyer's own `buy` command runs in the foreground, with no buyer daemon, when the buyer gives its opt-in flag. The loop MUST probe the reachability of the deal's disclosed access endpoint through a probe each compute domain injects, so the buyer half learns no credential format, one probe starting every configured interval on a monotonic clock, so that a step of the wall clock cannot postpone one, each cut off at a probe timeout no longer than the interval; after the configured threshold of consecutive failed probes it MUST journal the probe evidence it acted on and then send the buyer's ordinary entitled stop and hint through the canonical rate buyer end, and exit. It MUST exit also when the deal ends by another path or the buyer interrupts it, and it MUST NOT send anything the buyer could not send by hand. The opt-in, interval and threshold MUST be persisted per deal in the buyer's store, and each domain's resume of a buy run MUST re-enter the loop where the deal still runs. A loop restarted after its stop was journaled MUST send no second stop: it resumes the journaled one under its operation key until the authority answers it. A stop the payment authority refuses MUST end the loop with a rejected outcome, never a stopped one: the watchdog MUST send nothing further, MUST report that the deal is not stopped and billing continues, naming the buyer's immediate surrender as the route left to it, and the `buy` command MUST exit nonzero, as `end` does for a stop the authority did not accept. Every probe, passed or failed, MUST record its instant per deal beside the opt-in. The buyer's read of a run's deal, registered from the buyer half for both compute domains, MUST show `monitored` while `now − last probe ≤ interval + probe timeout` plus a small fixed grace, `stopped` once the watchdog has journaled its stop, which says the watchdog decided to stop and not that the authority accepted the stop, beside the lifecycle read's payment state, and `unmonitored` otherwise, a deal never opted in included. The buyer half MUST compute the status when it composes the buyer's read; it MUST NOT be a field of `LifecycleRead` or any lifecycle wire model, and the storefront neither sees nor reports it. Wherever the watchdog is described, its bound MUST be stated as conditional: detection within at most `interval × threshold + probe timeout` after the disclosed endpoint stops accepting connections, the one failure it covers, only while the monitor runs, with the stop's acknowledgement and any priced notice after that and billing running until the stop lands. The `buy` command MUST state that bound only while the monitor runs.

#### Scenario: The threshold of failed probes is reached
- **GIVEN** a rate deal whose buyer opted into the watchdog with threshold 3
- **WHEN** three consecutive probes of its disclosed access fail, with no passing probe between them
- **THEN** the watchdog journals the three failed probes with their instants, sends one ordinary payer stop and hint, and exits
- **AND** two failures followed by a passing probe send nothing

#### Scenario: The last probe is stale
- **GIVEN** a deal that opted in, whose `buy` command was killed after its last probe
- **WHEN** the buyer reads the deal later than one interval, the probe timeout and the grace after that probe
- **THEN** the read shows `unmonitored`, never `monitored`, although the opt-in is unchanged

#### Scenario: A restarted run resumes the watchdog
- **GIVEN** a deal that opted in and still runs, and a `buy` command that stopped
- **WHEN** the buyer resumes the buy run
- **THEN** the loop re-enters and the read shows `monitored` once it records a probe
- **AND** when the watchdog had already journaled its stop, the resumed loop sends no second stop and the read shows `stopped`

#### Scenario: The payment authority refuses the watchdog's stop
- **GIVEN** a rate deal whose watchdog reached its threshold and journaled its stop
- **WHEN** the payment authority rejects that stop, on its first send or on a resumed run
- **THEN** the watchdog exits with a rejected outcome, sends nothing further, and reports that billing continues and that immediate surrender is the buyer's remaining route
- **AND** the `buy` command exits nonzero, its watchdog outcome `rejected`, never `stopped`

### Requirement: Stop requests are distinct from final stops

A raw stop request MUST NOT end delivery. The lifecycle contracts MUST carry each part's verified rate bounds and its pending and final stops (`PaymentPartObservation`, `AuthorityView.parts`) and a payment event's treatment (`PaymentEvent.settles_through`). Because notice maturity can carry no new event sequence, the watch MUST read each part's final stop outside its event cursor and record it once by authority record, refusing a replay that changes the recorded end. The lifecycle read and list MUST carry every field of their models, defaults included.

#### Scenario: A stop request is pending

- **WHEN** the authority records a stop request effective in the future
- **THEN** the watch records no end, and read exposes the pending stop

#### Scenario: Notice matures without a new event

- **GIVEN** the watch consumed a stop request's event in an earlier poll
- **WHEN** the authority's final stop appears with no new event sequence
- **THEN** the watch records the end once, by the stop's authority record
- **AND** a later read changing that stop's end is refused

### Requirement: Delivery authorization delegates payment interpretation

kit/deal-servicing MUST own authorize_delivery for commit, dispatch, start and disclose with durable allow/refuse/pending, reason, operation ID and evidence references. The foundation payment-adapter protocol MUST expose authorize(phase, evidence, billing) and start_billing(keys, activated_delivery_evidence). `billing` is optional: end service's journaled billing-start intent, its operation key and, once recorded, its result, which end service MUST pass at disclosure. `keys` are the operation keys of end service's one billing-start intent and MUST carry its operation store, so a mechanism records each operation it derives before any I/O. Generic servicing MUST NOT interpret hosted part fields; once-only adapters MUST validate commitment evidence and use no-op billing start.

authorize_delivery MUST ask the deal's payment adapter for every phase, whatever the deal's parts; a servicing declaration enables rate offers and does not decide their delivery. The first `allow` or `refuse` journaled for a phase at an admission revision MUST stand for that revision: when the adapter later answers that phase differently at the same revision, end service MUST return `pending`, naming the changed answer, and MUST NOT journal it, so a changed answer only holds a phase back until the revision moves.

For a deal whose committed seller projection is not once-only, end service's admission MUST NOT record the delivery-deadline end or journal its filing until a successful payment observation made at or after the deadline shows no lawful end effective at or before it; while the payment authority cannot be read the deal MUST stay unended with nothing filed. Each compute domain's recovery MUST read the payment authority before it admits a missed deadline. A once-only deal, and a deal with no committed seller projection, which no payment watch observes, keep admission's deadline rule unchanged.

#### Scenario: A rate deal is committed
- **GIVEN** a committed deal whose seller projection is not once-only, under a composition declaring the rate treatments its option uses
- **WHEN** delivery asks authorize_delivery to commit it
- **THEN** end service asks the payment adapter and journals its answer, and an `allow` lets delivery place the deal's capacity

#### Scenario: A once-only deal is committed
- **WHEN** delivery asks authorize_delivery to commit a deal whose seller projection is once-only
- **THEN** end service asks the payment adapter as before

#### Scenario: The payment authority's answer changes while a deal waits for its start
- **GIVEN** a rate deal whose commit was allowed and journaled at revision 4 and which waits for its Agreement start
- **WHEN** the next drive asks the commit again at revision 4 and the payment adapter answers `pending` because its snapshot is unavailable
- **THEN** end service returns `pending`, the journaled `allow` is unchanged, and nothing is raised
- **AND** a later drive whose adapter answers `allow` proceeds

#### Scenario: A stop the watch has not yet recorded refuses a phase
- **GIVEN** a rate deal whose commit was allowed and journaled at revision 4, and whose buyer's stop the payment authority has recorded but the watch has not
- **WHEN** a drive asks the commit again at revision 4 and the payment adapter refuses it
- **THEN** end service returns `pending` without journaling the refusal
- **AND** once the watch records the stop the revision moves and admission answers ended

#### Scenario: An undelivered rate deal passes its delivery deadline
- **GIVEN** a rate deal never available, whose buyer has not stopped
- **WHEN** it is driven after its delivery deadline, following a payment observation made after the deadline
- **THEN** admission records seller non-delivery at the deadline and journals the seller's `delivery_end(cause=payee, delivered=false)` filing

#### Scenario: A buyer stops while the storefront is down
- **GIVEN** a rate deal never available whose buyer's stop took effect at the payment authority before the delivery deadline, while the storefront was down and the hint was lost
- **WHEN** the storefront recovers after the deadline
- **THEN** recovery reads the authority before admitting the deadline, records the buyer's lawful end, and journals no seller non-delivery filing

#### Scenario: The payment authority is unreadable at the deadline
- **GIVEN** a rate deal never available
- **WHEN** it is driven after its delivery deadline and the payment authority cannot be read
- **THEN** no end is recorded and no filing is journaled, and a later drive after a successful read admits the deadline

#### Scenario: A financial decision is pending
- **WHEN** the injected adapter cannot resolve authority evidence for dispatch
- **THEN** delivery stays pending and a later allow still cannot override end-service admission

#### Scenario: Disclosure reads the journaled billing start
- **GIVEN** end service has journaled its billing-start intent and recorded its result
- **WHEN** delivery asks authorize_delivery to disclose
- **THEN** the adapter receives that intent's operation key and recorded result
- **AND** no other phase receives a billing start

### Requirement: Each deal's servicing steps run in one kit-owned order

kit/deal-servicing MUST own the order in which a storefront services a page of deals, and each compute storefront's `deal-servicing` loop MUST run it, contributing only its domain's steps and a respondent port that answers whether an authority's credential is usable and builds a deal's dispute adapter from its binding. Each cycle MUST first drive the physical end of every deal on its page, then discover counterparty cases, once per dispute authority, resolving each listed case to its local deal itself, then run for each deal: the authorities read, the domain's recovery steps, the physical end, local reconciliation, site-report correction, filing dispatch and the physical end again. Every step MUST run in its own error isolation, so a failed step does not skip the steps after it, a failed physical end in the leading pass MUST NOT skip another deal's, and a failed discovery at one authority MUST NOT skip another authority's discovery or any deal's steps. A deal with no dispute authority, or whose authority's credential is unusable, MUST be left out of discovery. A cycle MUST page every registered deal, reading the payment and dispute authorities only for committed deals and dispatching filings only in its filing step, and MUST keep its page position durably in kit-owned servicing state. Local reconciliation MUST admit a missed delivery deadline and, once admission allows, record the deal's own term-end final request at the Agreement's end, classified as the term end, in every compute domain. Local reconciliation MUST also record a payments deal's end on an unconfirmed funded instant once its pool's bound has passed, and resolve such an end once a verified read decides it, after the cycle's authorities read, in every compute domain.

#### Scenario: A physical failure does not skip filings

- **GIVEN** a deal with a journaled `delivery_end` filing whose physical end fails because the site cannot be reached
- **WHEN** the `deal-servicing` loop runs a cycle
- **THEN** local reconciliation, site-report correction and filing dispatch still run for that deal, and the physical end is attempted again after them

#### Scenario: A recorded end waits behind no authority read

- **GIVEN** a page whose earlier deals' payment and dispute authorities do not answer, and a later deal with an end recorded before the cycle
- **WHEN** the `deal-servicing` loop runs a cycle
- **THEN** the later deal's physical end is dispatched before any authority is read or any counterparty case discovered

#### Scenario: An end a deal's own read discovers is torn down after its steps

- **GIVEN** a deal whose payment authority's read records a stop as its end, followed on the page by deals whose dispute authority does not answer
- **WHEN** the `deal-servicing` loop runs a cycle
- **THEN** that deal's physical end runs in its own steps, before the later deals' steps

#### Scenario: Both domains record their own term end

- **WHEN** a VM deal and a bare-metal deal each reach the Agreement's end with no earlier end recorded
- **THEN** each storefront records its own term-end final request classified as the term end, and drives its physical end

#### Scenario: Both domains end an unconfirmed funded instant

- **WHEN** a VM deal and a bare-metal deal, each from a pool stating a bound, pass their funded instant plus that bound with the payment authority out of reach
- **THEN** each storefront's local reconciliation records the end with its classification pending after that cycle's failed authorities read, and the physical end runs in the deal's own steps

#### Scenario: The page position survives a restart

- **WHEN** a storefront restarts between two cycles of its `deal-servicing` loop
- **THEN** the next cycle resumes from the durable page position

#### Scenario: Counterparty cases are discovered per authority

- **WHEN** a page holds several deals under one dispute authority, some paid through Arkhai payments and one through Alkahest
- **THEN** the cycle runs one respondent discovery for that authority before the per-deal steps, whichever deal comes first on the page

#### Scenario: One authority's discovery fails

- **GIVEN** a page holding deals under two dispute authorities
- **WHEN** the first authority's respondent listing cannot be read
- **THEN** the failure is logged naming the authority, the second authority's discovery still runs, and every deal's steps still run

#### Scenario: An authority's credential is unusable

- **WHEN** a page holds a deal whose dispute authority's credential cannot build a client
- **THEN** the deal is left out of respondent discovery, shows repair required for its missing credential, and its other steps still run

### Requirement: A lifecycle submit answers a recorded operation first

A seller's lifecycle submit whose `operation_key` is already recorded for its
negotiation with the same request MUST be answered from that record before the
Agreement authority's credential availability or any other check governing a new
submission is evaluated.

#### Scenario: A dispute submit is retried after its credential was removed

- **WHEN** a seller's dispute submit applies, its acknowledgement is lost, the
  Agreement authority's credential is then removed, and the submit's exact retry
  arrives
- **THEN** the storefront answers the recorded submission, and does not reject the
  retry as needing repair

### Requirement: A site's activation-lapse report is classified by its cause and its phase

The compute-family classification of a site's `lease_ended` report MUST treat a report carrying the activation-deadline phase as an activation lapse only when it carries the activation-lapse cause: an echo where the storefront recorded its own delivery-deadline failure, whichever of the two instants is earlier, a seller failure where nothing was available and no earlier lawful end is recorded, and unclassified while a deal that is not once-only waits for its payment observation. A report carrying the activation-deadline phase under cause `release_failed` MUST be read as an echo of the end already classified, not as a second end.

#### Scenario: The site reclaims a lease the storefront never delivered

- **WHEN** a once-only deal with nothing available receives a site report with the activation-lapse cause and phase, and no earlier lawful end is recorded
- **THEN** end service classifies the end as a seller failure, an activation lapse

#### Scenario: A teardown fails after a lapse

- **WHEN** a site report with the activation-deadline phase and cause `release_failed` follows an activation-lapse report for the same lease
- **THEN** it is retained as evidence and no second end is classified

#### Scenario: A release fails at the site's claim

- **WHEN** a once-only deal with nothing available and no earlier lawful end receives, from one site transaction, an activation-lapse report and then a report with the activation-deadline phase and cause `release_failed`
- **THEN** end service classifies the first as a seller failure, an activation lapse, and retains the second as evidence of the same end

#### Scenario: A site's clock runs behind the storefront's

- **WHEN** the storefront has recorded a deal's missed delivery deadline, and then receives a site report with the activation-lapse cause and phase whose instant is earlier than that deadline
- **THEN** end service classifies the report as an echo of the recorded failure, the deal's end stays the missed deadline, and no second filing is journaled

### Requirement: A storefront acknowledges a lease-end report of a reservation outside its deals

A compute storefront MUST answer a lease-end report pushed by the reporting site's own service peer, for a reservation none of its deals holds, such as one an administrator reserved, by acknowledging it and recording nothing. It MUST NOT answer such a report with 404, which the site reads as a storefront that takes no lease-end reports and parks every later report to it with.

#### Scenario: An administrator's reservation is released

- **WHEN** a site releases a reservation an administrator made outside any deal and pushes its lease-end report to the storefront
- **THEN** the storefront acknowledges the report and records nothing, and the site's later reports to it are still delivered

### Requirement: A funded instant no read confirms ends delivery at its pool's bound

kit/deal-servicing MUST end a payments deal's delivery, in every compute domain, when its paid-through instant has passed unconfirmed for the number of seconds its pool stated. The paid-through instant is the instant past which the payment authority pays for nothing more, and MUST be the `deadline` of the latest verified payment view the watch saved for the deal, the earliest of each rate part's end, funded instant, pending stop and final stop; a pending stop counts because the earliest pending stop cannot be withdrawn, and the rule MUST NOT record a pending stop as the deal's end. A verified payment read whose instant, taken on the storefront's clock before the read is sent, is at or after that instant MUST confirm it only when it shows a later paid-through instant, which replaces it, or the mechanism's own stop, which the watch records as that end; a verified read showing neither MUST confirm nothing, and a failed, unverified or refused read MUST confirm nothing. The bound MUST be the `unconfirmed_funding_seconds` the deal's delivery record carries: a number of seconds, none, or unresolved. Each compute domain MUST resolve the deal's pool from its trusted listing binding and read its site projection's value for that pool when it first registers the deal, and pass it: a number for a pool stating one; none for a pool stating `none` or nothing, a pool the projection does not carry, or a trusted binding that names no pool; and unresolved where the projection cannot be read, the record then keeping the pool's site and pool identity. A missing binding or a failed binding lookup MUST NOT read as none: a failed lookup fails the registration, and a deal with no trusted binding is refused with a diagnosis. A record a marketplace 0.4.0 storefront wrote MUST read as none. A later registration MUST NOT change the bound. While the bound is unresolved the rule MUST record no end and delivery MUST NOT wait, and each cycle's local reconciliation MUST read the recorded pool again through a pool-bound reader the domain composes into the servicing cycle, keyed by the site and pool identity, and freeze the first number or none it answers under the record's revision in the reconciliation's own transaction, after which the rule applies as it would have from registration. Where the record carries a bound N and nothing has confirmed the paid-through instant, local reconciliation MUST record a final request once the storefront's clock is at or after that instant plus N, at that instant plus N, with its classification pending, its source naming the instant it counted from and its evidence the verified read that last reported it. A deal whose record carries no bound, a deal with no saved verified view or whose view has no deadline, and a deal whose deadline is at or after the Agreement's end MUST NOT be ended by this rule. The rule MUST read no balance, amount or price and MUST NOT derive an instant from them. Physical work MUST NOT wait for the end's classification.

#### Scenario: The payment authority is out of reach past the funded instant

- **GIVEN** a delivered on-demand deal whose pool stated 900 seconds, and whose last verified read, made at 11:58, reported the deal funded through 12:00
- **WHEN** every read after 12:00 fails, and a cycle runs at 12:16
- **THEN** the storefront records a final request at 12:15:00 with its classification pending, files nothing, and drives the deal's physical end

#### Scenario: The bound has not yet passed

- **GIVEN** the same deal, the payment authority out of reach since 12:00
- **WHEN** a cycle runs at 12:05
- **THEN** nothing is recorded

#### Scenario: A read showing neither confirms nothing

- **GIVEN** the same deal
- **WHEN** a read at 12:05 verifies and shows the deal funded through 12:00 with no stop, and every later read fails until a cycle at 12:16
- **THEN** the storefront records the final request at 12:15:00 with its classification pending

#### Scenario: A top-up is read in time

- **GIVEN** the same deal
- **WHEN** a read at 12:01 verifies and shows the deal funded through 13:00
- **THEN** nothing is recorded, and the rule counts from 13:00

#### Scenario: A pool stating nothing serves on

- **GIVEN** a delivered on-demand deal whose pool stated nothing, or `none`
- **WHEN** the payment authority stays out of reach long past the deal's funded instant
- **THEN** no end is recorded until a read succeeds, as under marketplace 0.4.0

#### Scenario: A deal registered before the bound existed

- **WHEN** a storefront upgraded from marketplace 0.4.0 services a deal a 0.4.0 storefront registered
- **THEN** the deal's record carries no bound, and the deal serves on until a read succeeds

#### Scenario: The pool's bound changes after registration

- **GIVEN** a deal registered while its pool stated 900 seconds
- **WHEN** the operator changes the pool to state 3600 seconds and the storefront registers the deal again
- **THEN** the deal's record still carries 900 seconds

#### Scenario: The pool cannot be read at registration

- **GIVEN** a deal from a pool stating 900 seconds, registered while the storefront held no resource-pool generation for its site
- **WHEN** the deal is delivered, and a later cycle's local reconciliation reads the pool once the projection has loaded
- **THEN** the deal was delivered without waiting, its record carried an unresolved bound with the pool's site and pool identity until then, and from that cycle it carries 900 seconds, which no later read or registration changes

#### Scenario: A listing bound to no pool

- **WHEN** a deal is registered from a listing whose trusted binding names a specific resource and no pool
- **THEN** its record carries no bound, and the deal serves on until a read succeeds

#### Scenario: A deal with no trusted listing binding

- **WHEN** a domain registers a deal whose listing has no trusted binding
- **THEN** the registration is refused with a diagnosis, and no bound is recorded as none

#### Scenario: A bound resolved after the instant plus N has passed

- **GIVEN** a deal whose bound was unresolved, whose last verified read reported it paid through 12:00, and whose pool states 900 seconds
- **WHEN** the payment authority stays out of reach, and the first cycle to read the pool runs at 12:30
- **THEN** that cycle freezes 900 seconds and records the final request at 12:15:00 with its classification pending

#### Scenario: A pending stop comes before the funded instant

- **GIVEN** a delivered deal whose pool stated 900 seconds, and whose last verified read showed it reserved through 13:00 with a pending stop at 11:50
- **WHEN** every read after 11:50 fails, and a cycle runs at 12:06
- **THEN** the storefront records a final request at 12:05:00 with its classification pending, counted from 11:50, and records no end at 11:50 itself

#### Scenario: The funded instant is the Agreement's end

- **GIVEN** a deal whose saved view's deadline is the Agreement's end, its pool stating a bound
- **WHEN** the payment authority is out of reach past the Agreement's end
- **THEN** reconciliation records the term end at the Agreement's end, and this rule records nothing

### Requirement: An end on an unconfirmed funded instant resolves on the authority's later read

An end recorded on an unconfirmed paid-through instant MUST keep its classification pending until a verified payment read decides it, and MUST be resolved through the pending-correction resolution without changing the recorded end's attribution. A verified read showing the payment authority's stop effective at or before the recorded end MUST resolve it as an echo of that stop, whatever instant the read reports the deal reserved through, recording the stop on the request as its controlling end, with the stop's classification and no filing. Where that stop's own classification is pending, the recorded end MUST stay pending, with nothing filed and no second end recorded, and each cycle's local reconciliation MUST try again, resolving it as the stop's echo once the stop is classified. Only a verified read showing no such stop and the deal funded past the recorded end, by a later funded instant or by a stop effective after it, MUST resolve it as the seller's failure and journal the seller's `delivery_end(cause=payee)` filing on the recorded end, delivered when the deal was available.

#### Scenario: Funds had run out

- **GIVEN** an end recorded at 12:15 with its classification pending, counted from a funded instant of 12:00
- **WHEN** the payment authority becomes readable and shows the rate part's `terms` stop effective at 12:00
- **THEN** the watch records the stop at 12:00 classified exhaustion, which governs, the 12:15 end resolves as its echo, and nothing is filed

#### Scenario: The deal had in fact been funded

- **GIVEN** the same pending end at 12:15
- **WHEN** the payment authority becomes readable and shows the deal funded through 13:00, a top-up the storefront never saw having reserved it
- **THEN** the 12:15 end resolves as the seller's failure and the seller's `delivery_end(cause=payee)` filing is journaled with the 12:15 end, delivered

#### Scenario: A stop decides before the reserved instant

- **GIVEN** an end recorded at 12:05 with its classification pending, counted from a pending stop at 11:50 on a deal reserved through 13:00
- **WHEN** the payment authority becomes readable and shows the part's final stop effective at 11:50, and the deal still reserved through 13:00
- **THEN** the watch records the stop at 11:50, which governs, the 12:05 end resolves as its echo, and nothing is filed

#### Scenario: The stop the end echoes is itself pending

- **GIVEN** an end recorded at 12:05 with its classification pending, counted from a funded instant of 11:50, on a reserved deal whose entitlements let nobody end it early
- **WHEN** the payment authority becomes readable and shows the buyer's stop effective at 11:50, which the watch records with its classification pending
- **THEN** the 12:05 end stays pending, nothing is filed and no other end is recorded, and once the stop is classified a later cycle's local reconciliation resolves the 12:05 end as its echo with the stop's classification

### Requirement: Terminal settlement reaches end service through one step in both compute domains

Each compute storefront MUST route the settlement worker's terminal outcomes for an Alkahest obligation through one terminal-settlement step that kit/deal-servicing owns and both domains compose with one compute-family classifier, and MUST NOT end delivery on a terminal outcome by any other route. `expired`, `reclaimed` and `failed` MUST end the deal's delivery at the instant the storefront observes them, recorded with the cause `settlement_<outcome>`, source `settlement` and a source identity naming the obligation, classified as a payment `terms` stop is: the term end when that instant is at or after the Agreement's end, exhaustion before it, both lawful. The step MUST decide from the record's own state before the outcome reported: a record whose collection succeeded MUST be taken as `collected`, and one whose reclaim succeeded as `reclaimed`, whatever outcome the worker passed. `collected` and `manual_required` MUST end nothing, and a `manual_required` obligation stays on settlement servicing's operator status. Any other outcome, and a terminal report whose record names no obligation or no Agreement it serves, MUST end nothing, the step logging a diagnosed refusal naming the obligation, where the record has one, and the outcome received. The step MUST drive the deal's physical end once it records an end. An end a marketplace 0.4.0 storefront recorded for a terminal settlement MUST keep its recorded classification.

#### Scenario: An escrow fails before the Agreement's end

- **WHEN** the settlement worker reports `failed` for an Alkahest obligation on day ten of a thirty-day VM deal, and on a bare-metal deal alike
- **THEN** each storefront records an end at the instant it observed the outcome, with cause `settlement_failed`, classified exhaustion, files nothing, and drives the physical end

#### Scenario: An escrow expires uncollected

- **WHEN** the settlement worker reports `expired` for an Alkahest obligation after the Agreement's end
- **THEN** the end is recorded and classified the term end, and the term end reconciliation recorded at the Agreement's end still governs

#### Scenario: The worker cannot tell

- **WHEN** the settlement worker reports `manual_required` for an Alkahest obligation
- **THEN** no end is recorded, and the obligation stays on operator status

#### Scenario: The seller is paid

- **WHEN** the settlement worker reports `collected`
- **THEN** no end is recorded

#### Scenario: A collection reported as a generic terminal state

- **WHEN** the settlement worker reports `terminal` or `ready` for an Alkahest obligation whose record shows its collection succeeded
- **THEN** the step takes it as `collected`: no end is recorded and no refusal is logged

#### Scenario: The worker reports a generic terminal state

- **WHEN** the settlement worker reports `terminal`, or another outcome than the five it names, for an Alkahest obligation whose record shows neither a succeeded collection nor a succeeded reclaim, or reports an outcome for a record naming no Agreement
- **THEN** no end is recorded, and the step logs a diagnosed refusal naming the obligation and the outcome

#### Scenario: A pending terminal-settlement end from 0.4.0

- **GIVEN** a VM deal whose terminal settlement a marketplace 0.4.0 storefront recorded with its classification pending
- **WHEN** an upgraded storefront services the deal
- **THEN** the end and its pending classification stay as recorded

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
