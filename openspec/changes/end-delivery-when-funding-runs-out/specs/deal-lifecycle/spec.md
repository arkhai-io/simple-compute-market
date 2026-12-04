## ADDED Requirements

### Requirement: A funded instant no read confirms ends delivery at its pool's bound

kit/deal-servicing MUST end a payments deal's delivery, in every compute domain, when its funded instant has passed unconfirmed for the number of seconds its pool stated. The funded instant MUST be the `deadline` of the latest verified payment view the watch saved for the deal, the earliest of each rate part's end, funded instant, pending stop and final stop. A verified payment read whose instant, taken on the storefront's clock before the read is sent, is at or after that instant MUST confirm it only when it shows a later funded instant, which replaces it, or the mechanism's own stop, which the watch records as that end; a verified read showing neither MUST confirm nothing, and a failed, unverified or refused read MUST confirm nothing. The bound MUST be the `unconfirmed_funding_seconds` the deal's delivery record carries, which each compute domain MUST pass from its site projection's value for the deal's pool when it first registers the deal, recording none where that projection cannot be read, and which a later registration MUST NOT change. Where the record carries a bound N and nothing has confirmed the funded instant, local reconciliation MUST record a final request once the storefront's clock is at or after the funded instant plus N, at the funded instant plus N, with its classification pending, its source naming the funded instant it counted from and its evidence the verified read that last reported it. A deal whose record carries no bound, a deal with no saved verified view or whose view has no deadline, and a deal whose deadline is at or after the Agreement's end MUST NOT be ended by this rule. The rule MUST read no balance, amount or price and MUST NOT derive an instant from them. Physical work MUST NOT wait for the end's classification.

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

#### Scenario: The funded instant is the Agreement's end

- **GIVEN** a deal whose saved view's deadline is the Agreement's end, its pool stating a bound
- **WHEN** the payment authority is out of reach past the Agreement's end
- **THEN** reconciliation records the term end at the Agreement's end, and this rule records nothing

### Requirement: An end on an unconfirmed funded instant resolves on the authority's later read

An end recorded on an unconfirmed funded instant MUST keep its classification pending until a verified payment read decides it, and MUST be resolved through the pending-correction resolution without changing the recorded end. A verified read showing the payment authority's stop effective at or before the recorded end MUST resolve it as an echo of that stop, naming the stop as its controlling end, with the stop's classification and no filing. A verified read showing the deal funded past the recorded end, by a later funded instant or by a stop effective after it, MUST resolve it as the seller's failure and journal the seller's `delivery_end(cause=payee)` filing on the recorded end, delivered when the deal was available.

#### Scenario: Funds had run out

- **GIVEN** an end recorded at 12:15 with its classification pending, counted from a funded instant of 12:00
- **WHEN** the payment authority becomes readable and shows the rate part's `terms` stop effective at 12:00
- **THEN** the watch records the stop at 12:00 classified exhaustion, which governs, the 12:15 end resolves as its echo, and nothing is filed

#### Scenario: The deal had in fact been funded

- **GIVEN** the same pending end at 12:15
- **WHEN** the payment authority becomes readable and shows the deal funded through 13:00, a top-up the storefront never saw having reserved it
- **THEN** the 12:15 end resolves as the seller's failure and the seller's `delivery_end(cause=payee)` filing is journaled with the 12:15 end, delivered

### Requirement: Terminal settlement reaches end service through one step in both compute domains

Each compute storefront MUST route the settlement worker's terminal outcomes for an Alkahest obligation through one terminal-settlement step that kit/deal-servicing owns and both domains compose with one compute-family classifier, and MUST NOT end delivery on a terminal outcome by any other route. `expired`, `reclaimed` and `failed` MUST end the deal's delivery at the instant the storefront observes them, recorded with the cause `settlement_<outcome>`, source `settlement` and a source identity naming the obligation, classified as a payment `terms` stop is: the term end when that instant is at or after the Agreement's end, exhaustion before it, both lawful. `collected` and `manual_required` MUST end nothing. The step MUST drive the deal's physical end once it records an end. An end a marketplace 0.4.0 storefront recorded for a terminal settlement MUST keep its recorded classification.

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

#### Scenario: A pending terminal-settlement end from 0.4.0

- **GIVEN** a VM deal whose terminal settlement a marketplace 0.4.0 storefront recorded with its classification pending
- **WHEN** an upgraded storefront services the deal
- **THEN** the end and its pending classification stay as recorded

## MODIFIED Requirements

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
