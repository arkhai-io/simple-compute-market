## MODIFIED Requirements

### Requirement: Delivery commits the Agreement window

Every reserve, commit and recovery MUST use the Agreement's `start_utc` and `start_utc + duration_seconds` under the same reservation identity, except a deal under the paid-term rule: an immediate one reserves and commits its envelope, as "An immediate paid-term deal's term runs from durable usable access" states, and a scheduled one reserves its signed window with its preparation start, as "A scheduled paid-term deal is armed before its start and opened at it" states. Delivery MUST NOT substitute the current time for a start or a default for a duration; missing or conflicting timing MUST be repair-required without replacing an existing resource. Late settlement MUST shorten service and MUST NOT move the end of a deal under the existing rule. Every commit of a deal under the existing rule MUST also carry the deal's accepted `delivery_deadline_seconds` as end service's delivery record holds it, in both domains through the one commit step, and MUST omit it where the record holds none; an immediate paid-term commit MUST carry the deal's `readiness_seconds` in its place, and a scheduled paid-term commit MUST carry none. A commit MUST NOT carry the deal's commitment instant.

#### Scenario: Settlement completes late

- **GIVEN** an Agreement under the existing rule from 12:00 through 14:00
- **WHEN** settlement completes at 12:30
- **THEN** both domains commit 12:00 through 14:00, on the first attempt and on every retry

#### Scenario: Recovery lacks timing

- **WHEN** an unfinished delivery has no valid accepted start or duration
- **THEN** it is repair-required with its recorded resource, not a replacement or a guessed hour

#### Scenario: A deal accepted a delivery deadline

- **WHEN** delivery commits a deal under the existing rule whose delivery record holds an accepted deadline of 1800 seconds
- **THEN** the commit carries 1800 seconds and no commitment instant, on the first attempt and on every retry

#### Scenario: A deal accepted no delivery deadline

- **WHEN** delivery commits a deal whose option carries no lifecycle terms
- **THEN** the commit carries no accepted deadline

#### Scenario: An immediate paid-term deal commits its envelope

- **GIVEN** an immediate paid-term Agreement accepted at 12:00:00 with an approval expiry of 12:15:00, a readiness allowance of 1800 seconds and a duration of 14400 seconds, and a clock bound of 5 seconds
- **WHEN** delivery reserves and commits it
- **THEN** the reservation and the commit name 12:00:00 through 16:45:05, and the commit carries 1800 seconds

#### Scenario: The site's deadline follows the deal's when the start has passed

- **GIVEN** a deal with an accepted deadline of 1800 seconds whose Agreement start has passed when delivery commits it, after its approval
- **WHEN** the site's clock is offset from the clock the delivery record's deadline is read on, ahead or behind
- **THEN** in real time the activation deadline the site records falls after the deadline the delivery record holds for that deal

#### Scenario: A future start bounds the site's deadline by the clocks' offset

- **GIVEN** a deal with an accepted deadline of 1800 seconds whose Agreement start follows the commit
- **WHEN** the site's clock is ahead of the storefront's by an offset within the stated clock bound
- **THEN** in real time the activation deadline the site records falls no more than that offset before the deadline the delivery record holds for that deal

### Requirement: A deal that starts later waits for its start

Capacity MAY be committed at settlement before the Agreement start. For a deal under the existing rule, dispatch, activation, billing start and disclosure MUST NOT happen before `start_utc`. For a scheduled deal under the paid-term rule, dispatch, verification, activation, billing start and the disclose authorization MAY happen inside the preparation window the site admitted, and disclosure, and the host's access, MUST NOT happen before `start_utc`. Before a deal may act, `drive` MUST return `waiting` with the instant it may next act as its wake time — the start, or the preparation window's start — release the deal's convergence claim, and leave the deal to the domain's existing recovery worker, which MUST recheck admission when the deal is driven again.

#### Scenario: A forward reservation waits

- **WHEN** an Agreement under the existing rule starting at 12:00 settles at 10:00
- **THEN** the reservation is committed for 12:00 through 14:00 at 10:00 and nothing is dispatched
- **AND** at 12:00 the domain's worker drives the deal, admission passes and dispatch begins

#### Scenario: An end is recorded while a deal waits

- **WHEN** the buyer's end is recorded at 11:00 for a deal waiting for a 12:00 start
- **THEN** at 12:00 admission refuses and nothing is dispatched

#### Scenario: A scheduled paid-term deal is prepared before its start

- **GIVEN** a scheduled paid-term Agreement from 09:00 through 13:00 with a readiness allowance of 1800 seconds, settled the day before
- **WHEN** the domain's worker drives it at 08:30
- **THEN** it is dispatched, activated and armed before 09:00, and nothing is disclosed and no buyer key is accepted before 09:00

### Requirement: Activation precedes billing start and availability

After ready evidence, admission for `activate` and, under the paid-term rule, the verification the deal's mode requires, the path MUST call `CapacityEffects.activate_lease` for the binding's site no earlier than the Agreement start, except that a scheduled paid-term deal's prepared lease MAY be activated from its preparation start. On success it MUST record the site's `activated_at_utc` once through the progress port and adopt the lease's current end; it MUST NOT extend or restore an end. On a 409 it MUST read the lease through the compute contract's `LeaseView`, entering the end hand-off for a `releasing` or `released` lease and repair-required otherwise; on a 404, or when the site cannot be asked or answers unsigned, the deal MUST be repair-required and MUST NOT be treated as activated. Activation is never delivery.

#### Scenario: A truncation precedes activation

- **WHEN** end service truncates a lease to 13:00 before activation
- **THEN** activation records the site's instant and the deal's lease ends at 13:00

#### Scenario: Expiry claims the lease first

- **WHEN** activation is refused with 409 and `LeaseView` shows the lease `releasing`
- **THEN** no billing start is issued and the deal goes to the end hand-off

#### Scenario: The site cannot activate

- **WHEN** the activation call reaches no site, or is answered without a valid signature
- **THEN** the deal is repair-required, its activation instant stays null, and the call is retried later

#### Scenario: A prepared lease is activated during preparation

- **WHEN** a scheduled paid-term deal starting at 09:00 is armed at 08:41
- **THEN** its lease is activated at 08:41, and the deal is not available until its opening is evidenced after 09:00

### Requirement: Availability and convergence have explicit meanings

Available MUST mean readiness, activation, billing start and disclose authorization are durable, without any buyer read; under the paid-term rule it MUST additionally mean the verification the deal's mode requires is journaled: for an immediate deal its pass, before activation, and for a scheduled deal its opening evidence, after its start. A scheduled paid-term deal whose readiness, activation, billing start, disclose authorization and arming evidence are durable before its start is armed, and armed MUST NOT be read as available or delivered. Converged MUST additionally mean the domain's continuation — an Alkahest claim or evidence publication — is acknowledged, or that the domain has none.

An end due after availability MUST NOT stop the continuation, which settles service already delivered. Every drive of an available deal MUST run the continuation and then reconcile a due end: while the continuation is unacknowledged and an end is due, `drive` MUST return `pending`; once it is acknowledged, or the domain has none, it MUST return `ended`, never `available` or `converged`.

#### Scenario: A buyer never reads

- **WHEN** a deal's ready evidence, activation, billing start and disclose authorization complete
- **THEN** `available` is recorded although the buyer has made no request

#### Scenario: Provisioning is active while activation is unavailable

- **WHEN** provisioning reports an active fulfillment but the site has not
  acknowledged activation
- **THEN** the settlement wait remains unready, and reports ready only after a later
  delivery drive durably completes activation, billing start and disclose authorization
- **AND** recovery retains the same reservation and fulfillment

#### Scenario: An armed scheduled deal is not available

- **WHEN** a scheduled paid-term deal is armed at 08:41 for a 09:00 start
- **THEN** it is recorded armed and not available, and becomes available only when its opening probe after 09:00 is journaled

#### Scenario: Evidence publication is pending

- **WHEN** a deal is available but publishing its Alkahest evidence failed
- **THEN** `drive` returns `available`, not `converged`, and retries the publication without another fulfillment

#### Scenario: A buyer ends an available deal before its claim is acknowledged

- **WHEN** a buyer's end falls due for an available Alkahest deal whose claim is not yet acknowledged
- **THEN** the next drive runs the claim again and returns `pending`
- **AND** the drive after the claim is acknowledged returns `ended`, with no delivery failure recorded beside the buyer's end

### Requirement: Credentials are disclosed only through a live, admitted read

A buyer's credential read MUST require `available` or `converged`, or, for a scheduled paid-term deal, armed, together with the Agreement start reached and end service's admission; a scheduled paid-term deal's read MUST be admitted by the same admission that answers its host's access gate. It MUST fetch from provisioning's fulfillment result outside any transaction and recheck the revision and due end before the response is signed, discarding the fetched material if an end won. It MUST NOT read a payment snapshot. A credential-capable route's exact retry MUST run this read again. Because a recorded replay body names no route, each compute storefront MUST clear access material from every recorded body by its shape when it upgrades, leaving each record's status and completion in place.

#### Scenario: An end wins during the fetch

- **WHEN** an end is admitted after the fetch begins but before the response is authorized
- **THEN** the fetched material is discarded and disclosure is refused

#### Scenario: A credential read is retried after an end

- **WHEN** a buyer repeats an exact authenticated credential request after a locally admitted end
- **THEN** the read runs again and is refused, and no earlier response body is returned

#### Scenario: A bare-metal storefront upgrades with recorded access responses

- **WHEN** a bare-metal storefront starts on a database whose replay records hold a body with `method` `ssh` and its host, port and username
- **THEN** that body loses its host, port and username, and the record keeps its status and remains a completed outcome

#### Scenario: A response is already in flight

- **WHEN** a response was authorized before an end was admitted
- **THEN** no claim is made to retract it, and physical teardown revokes the disclosed access

#### Scenario: A scheduled buyer reads at its start

- **WHEN** the buyer of a scheduled paid-term deal armed for 09:00 reads its credentials at 08:59:59 and again at 09:00:00 on the storefront's clock
- **THEN** the first read is refused as not started and the second is admitted

## ADDED Requirements

### Requirement: Delivery is verified at the deal's own endpoint

The compute delivery path MUST verify a deal through a verification port each compute storefront fills, against the authoritative endpoint already bound to the signed deal and its pinned allocation only. A pass MUST establish the recorded reservation and fulfillment; the SSH host, by the host keys the deal's endpoint-identity record binds to that endpoint; the expected tenant user; the exact buyer public key from the signed provision terms, by a `publickey` query carrying no signature answered as acceptable; and that the buyer's instructions are retrievable, by reading provisioning's delivery and the endpoint-identity record directly, never through the buyer's credential read, discarding what it reads. The check MUST NOT add a seller key, ask for the buyer's private key, open a session, disclose anything to the buyer, or record any credential. A pass MUST read only a fulfillment result of the expected kind and version, in the `active` state, naming the deal's recorded fulfillment and reservation, whose delivery is of the expected kind and version; any mismatch MUST fail the check. The client MUST ask for the pinned keys' algorithms ahead of its others, so a server holding a pinned key beside keys of other types presents the pinned one, and only an exact pinned key passes. A failed check MUST NOT by itself establish non-delivery. A pass MUST NOT be presented as evidence of a GPU workload or of a buyer's login. A paid-term deal without an endpoint-identity record whose endpoint equals its delivery's MUST fail closed.

#### Scenario: The buyer's key is accepted at the deal's endpoint

- **WHEN** a VM deal's endpoint presents the host key its endpoint-identity record binds and accepts the buyer's signed public key for the tenant user
- **THEN** the check passes, and no seller key was added, no session was opened and nothing was disclosed

#### Scenario: The buyer's key is not installed

- **WHEN** a bare-metal paid-term deal's endpoint answers that the buyer's public key is not acceptable
- **THEN** the deal is not recorded available and stays in progress, and no end is recorded on that failure

#### Scenario: The host key differs from the pinned one

- **WHEN** the endpoint presents a host key other than the one its endpoint-identity record binds
- **THEN** the check fails and nothing is recorded as verified

#### Scenario: Provisioning serves no endpoint identity

- **WHEN** a paid-term deal's provisioning service answers 404 for its endpoint-identity record
- **THEN** the check fails closed and the deal is not recorded available

### Requirement: Verification passes are recorded as immutable evidence

Each pass MUST be journaled as one evidence item, classified `seller_assertion`, whose body is the exact bytes of its record — the negotiation, Agreement digest (the SHA-256 of the Agreement's canonical JSON (RFC 8785), as a delivery-end claim's `agreement` states it), reservation, fulfillment, the SHA-256 digests of the endpoint, of the tenant user and of the buyer's public key, each over its canonical JSON as provisioning's delivery and the signed provision terms state it, the observed host key's fingerprint and the endpoint-identity record's digest, the server's answer, the retrieval of the instructions and its storefront-clock instant — under a stable identity of the negotiation, fulfillment and kind: `delivery_verification` for an immediate deal's pass, a scheduled deal's opening probe or an existing-rule diagnostic pass, and `delivery_arming` for a scheduled deal's arming probe. Under the paid-term rule each item MUST be journaled before the step it gates. A retry with changed content MUST be refused. A failed attempt's latest reason MAY be kept on the domain's progress row and MUST NOT be evidence. No item MAY carry a host, port, tenant user or buyer key in the clear. Each item MUST be appended to any case filed for the deal.

#### Scenario: A retried pass changes nothing

- **WHEN** the check passes again for a deal whose evidence item is already journaled
- **THEN** the journaled item and its instant are unchanged

#### Scenario: An item carries no access material

- **WHEN** an immediate paid-term deal's pass is journaled before its activation
- **THEN** its body carries the digests of the endpoint, tenant user and buyer key, and neither the buyer nor a case reading it learns the host, port or user from it

### Requirement: An existing-rule deal's check is a diagnostic after availability

On a deal under the existing rule the check MUST run only after the existing `available` transition, once the drive's outcome is recorded and outside the deal's lock, and MUST NOT gate it; a failed check need not be repeated: a pass MUST be kept as a `delivery_verification` item, a failure MUST stay on the progress row, and neither MAY change the deal's availability, billing, deadline, filing or refund.

#### Scenario: An existing-rule deal fails the check

- **WHEN** a deal under the existing rule that provisioning reports active fails the check after it became available
- **THEN** its availability, billing start, deadline and end are what they would have been without the check, and no evidence item is journaled

#### Scenario: An existing-rule deal passes the check

- **WHEN** a deal under the existing rule passes the check after it became available
- **THEN** its evidence item is journaled and nothing else about the deal changes

### Requirement: An immediate paid-term deal's term runs from durable usable access

An immediate deal under the paid-term rule MUST reserve, hold and commit an envelope from the Agreement start to the once part's end plus the clock bound `b`, a key of `compute-delivery`'s configuration whose setting the operator handbook describes, `ceil(approval expiry + readiness_seconds + duration_seconds) + b`. Its order MUST be: the pass journaled, activation, billing start, `available`, then truncation of the lease to `available_at + duration_seconds + b` through the existing idempotent truncation. Its paid term MUST be `[available_at, available_at + duration_seconds]`, its end written once in the transaction that records `available_at`. The delivery record's service end is that paid term's end where one is recorded, and its `term_end` otherwise; end service's term-end recorder, admission, and the site, payment and terminal-settlement classifiers MUST read the service end wherever they read the term's end today, so end service ends the deal at the service end, classified `terms`, and the site's report of the truncated lease ending at the service end plus `b` MUST correlate with that end as `terms`. The truncation MUST NOT be recorded as an end. `available` MUST be durable by the commitment instant plus `readiness_seconds`, or non-delivery is established. The pass MUST NOT start the term.

#### Scenario: Delivery usable early in the allowance

- **GIVEN** an immediate paid-term deal of 14400 seconds with a readiness allowance of 1800 seconds and a clock bound of 5 seconds, committed at 12:00:30
- **WHEN** its pass is journaled at 12:07:12, its lease activated at 12:07:13, and `available` recorded at 12:07:14
- **THEN** its paid term is 12:07:14 through 16:07:14, its lease is truncated to 16:07:19, and the envelope's remainder returns to the site

#### Scenario: Recovery delays availability

- **WHEN** the storefront crashes after journaling the pass at 12:07:12 and recovers at 12:20:00
- **THEN** `available` is recorded at 12:20:02 and the paid term is 12:20:02 through 16:20:02

#### Scenario: The paid term ends naturally

- **GIVEN** an immediate paid-term deal whose paid term runs 12:07:14 through 16:07:14, its lease truncated to 16:07:19, and its envelope's `term_end` 16:45:05
- **WHEN** 16:07:14 passes and the site reports the lease ended at 16:07:19
- **THEN** end service records the deal's end at 16:07:14 classified `terms`, the site's report correlates with it as `terms`, and nothing is filed

### Requirement: A scheduled paid-term deal is armed before its start and opened at it

A scheduled deal under the paid-term rule MUST keep its signed window as its paid term. Inside its preparation window it MUST be provisioned, activated, its billing start and disclose authorization made durable, and an arming probe through the buyer's path MUST observe the pinned host key and the tenant with the buyer's key refused, journaled as a `delivery_arming` item; the deal is armed only once that item is journaled and the storefront has journaled its own `closed` answer to the gate question the arming probe raised, signed with the deal's gate key, which shows the host reached the storefront. Access MUST open at `start_utc` only by the storefront's admission, as "A scheduled deal's access opens by the storefront's decision" states. At `start_utc` on the storefront's clock the storefront MUST send one opening probe for the buyer's key; an acceptance by the pinned host answered within `δ` of the start MUST be journaled as the deal's `delivery_verification` pass and establish delivery for the whole signed window, and `available` MUST then be recorded at the instant it is established, never backdated. `δ` is 10 seconds and the reconciliation bound `r` is 300 seconds, constants of `paid_term.v1`. Non-delivery MUST be established at `start_utc` when the deal is not armed by then, and otherwise when the opening probe is refused, presents another host key or is not answered within `δ`, or when `available` is not durably recorded by `start_utc + r`, even if the buyer had access; `r` absorbs only a delay or a crash between journaling an opening probe accepted within `δ` and recording `available`, grants no delivery time, and an observation never journaled counts for nothing. Nothing MAY count an armed deal as delivered. In each domain, scheduled activation MUST stay off until the host's connection to the storefront is qualified on a real host of that domain: it is on only where the storefront's `scheduled_activation_enabled`, a boolean key of `compute-delivery`'s configuration, is set, off by default and read at each acceptance; while it is off, the domain's storefront MUST refuse a requested start on a paid-term option at acceptance, before any mandate is returned, naming the reason, and MAY still accept the option without a start under the immediate rule.

#### Scenario: A scheduled deal opens at its start

- **GIVEN** a scheduled paid-term deal from 09:00 through 13:00, armed at 08:41:12
- **WHEN** the opening probe sent at 09:00:00 is accepted at 09:00:00.4 and journaled at 09:00:01
- **THEN** `available` is recorded at 09:00:01, its paid term is 09:00:00 through 13:00:00, and its lease is not truncated

#### Scenario: A scheduled deal is not armed by its start

- **WHEN** a scheduled paid-term deal has no arming evidence at its 09:00 start
- **THEN** non-delivery is established at 09:00, its never-delivered filing is journaled, and nothing is disclosed

#### Scenario: A scheduled deal's opening fails

- **WHEN** an armed scheduled deal's opening probe at 09:00:00 is refused, or is not answered by 09:00:10
- **THEN** non-delivery is established, the credential read and the gate are refused, the resource is torn down, and the full return is filed

#### Scenario: The storefront is down across the start

- **WHEN** a storefront that stopped at 08:59 recovers at 09:10 with no opening probe journaled for a deal starting at 09:00
- **THEN** non-delivery is established at 09:05 and recorded at recovery, and the full return is filed

#### Scenario: The storefront recovers within the reconciliation bound

- **WHEN** an opening probe accepted at 09:00:00.4 is journaled at 09:00:01, the storefront stops before recording `available`, and recovers at 09:03
- **THEN** `available` is recorded at 09:03, and the paid term is still 09:00:00 through 13:00:00

#### Scenario: The host cannot reach the storefront while arming

- **WHEN** a scheduled paid-term deal's arming probe at 08:41 sees the buyer's key refused, but no gate question from its host reaches the storefront
- **THEN** the deal is not armed, and unless a later arming probe's gate question is answered before 09:00, non-delivery is established at 09:00

#### Scenario: Scheduled activation is held in the domain

- **WHEN** a buyer accepts a paid-term option asking for a 09:00 start from a bare-metal storefront whose domain's scheduled activation is still off
- **THEN** the acceptance is refused before any mandate is returned, naming the held scheduled activation, and an acceptance asking for no start proceeds under the immediate rule

#### Scenario: Scheduled activation is enabled in the domain

- **GIVEN** a VM storefront whose `scheduled_activation_enabled` is set after its domain's real-host qualification
- **WHEN** a buyer accepts a paid-term option asking for a 09:00 start that the earliest-start rule admits, and every other preflight check passes
- **THEN** the acceptance proceeds to the mandate under the scheduled rule

### Requirement: A scheduled deal's access opens by the storefront's decision

A scheduled paid-term deal's host MUST return the buyer's key to sshd only on the storefront's answer that the deal is open, asked per login attempt for the tenant user alone. Each question MUST be signed with the deal's gate key, a key pair the host generates while arming, whose public half the deal's endpoint-identity record carries; the storefront MUST verify the signature against that record and refuse any other question. The fulfillment request MUST carry only the storefront's origin and the deal's identity for the gate, no secret, and MUST carry them only in a form a provisioning service that predates the gate refuses rather than ignores. The host MUST act only on an answer received over TLS from the storefront origin the request names. The storefront MUST answer through the admission its credential read uses — the deal armed, its own clock at or past `start_utc`, end service admitting `DISCLOSE` — and MUST answer closed otherwise, whatever the host's clock or the requester knows; it MUST journal its `closed` answer to the arming probe's question. The storefront MUST journal the first open answer it gives as the deal's `opened_at`, once. The host MUST cache an open answer for the deal and stop asking. A host that cannot reach the storefront MUST stay closed. The gate key MUST admit that one question for that one deal and nothing else.

#### Scenario: A repeat renter tries before the start

- **WHEN** a buyer who knows a scheduled deal's endpoint and holds its key tries to log in at 08:59:58 on the storefront's clock
- **THEN** the host asks the storefront, the storefront answers closed with reason `not_started`, and the login is refused

#### Scenario: The gate opens at the start

- **WHEN** the opening probe at 09:00:00 makes the host ask
- **THEN** the storefront answers open, journals `opened_at` 09:00:00, and the host accepts the buyer's key and caches the answer

#### Scenario: The storefront is unreachable after opening

- **WHEN** the storefront is unreachable at 10:00 for a deal that opened at 09:00
- **THEN** the host still accepts the buyer's key from its cached answer

#### Scenario: A provisioning service predates the gate

- **WHEN** a storefront dispatches a scheduled deal's gated create or grant to a provisioning service that predates the gate
- **THEN** the service refuses the request and installs nothing, the buyer's key is never accepted before 09:00, and the deal ends in non-delivery with the full return

#### Scenario: A question signed with another key

- **WHEN** the storefront receives a gate question for a deal signed with a key other than the one its endpoint-identity record carries
- **THEN** it answers nothing open and journals no answer for the deal

### Requirement: A paid-term deal recovers without changing its evidence or term

A crash between a paid-term deal's steps MUST be recovered by the existing re-drive from the journaled records: activation of the same reservation and truncation to the same end MUST be repeated idempotently, a journaled instant MUST be returned as first recorded, and neither the evidence nor a recorded paid term MAY change. A crash before `available_at` MUST only start an immediate term later or end in non-delivery, and a scheduled deal's crash before `available_at` MUST end in non-delivery unless `available` is recorded by `start_utc + r`; a crash after it MUST leave end service ending the deal at its paid term's end while the next drive truncates the lease.

#### Scenario: A crash after availability and before truncation

- **WHEN** the storefront restarts after recording an immediate deal's `available_at` at 12:07:14 and before truncating its lease
- **THEN** the next drive truncates the lease to 16:07:19, end service ends the deal at 16:07:14, and the journaled pass, availability and term are unchanged
