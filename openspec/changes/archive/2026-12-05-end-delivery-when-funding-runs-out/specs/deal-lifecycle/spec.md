## ADDED Requirements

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

### Requirement: Pending correction resolves in the same journal

record_end MUST atomically retain any pending-classification slot beside the end. resolve_correction(source_ref, expected_revision, evidence, classification, filing_intent?, controlling_source_ref?) MUST atomically discharge it, adopt a verified controlling source's filing, or journal the fixed-basis filing in that journal, without changing the original request's source identity, instant, actor, cause, source or evidence. Where it resolves a request against a verified controlling source the stored request does not yet name, it MUST record that controlling source on the stored request in the same transaction as its classification, so the request is that end's evidence and never selected as an end of its own; a repeated resolution naming the same controlling source and classification MUST be admitted without change, and one naming another controlling source MUST be refused. Stale revisions MUST retry without a synthetic end or second journal. Physical work MUST NOT await classification.

#### Scenario: Evidence arrives after a pending end

- **WHEN** later verified evidence resolves an end's pending classification as seller failure
- **THEN** the same journal atomically resolves the slot and records its fixed-basis filing without repeating physical work

#### Scenario: An echo at the same instant as the stop it echoes

- **GIVEN** an unconfirmed-funding end recorded at 12:15 with its classification pending
- **WHEN** the watch records the payment authority's stop effective at 12:15, and the pending end is resolved as its echo
- **THEN** the stored request names the stop as its controlling end, its attribution is unchanged, and the deal's selected end is the stop, though the local end's source identity sorts first
