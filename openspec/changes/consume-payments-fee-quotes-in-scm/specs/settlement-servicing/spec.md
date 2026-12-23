## MODIFIED Requirements

### Requirement: The mandate binds the deal and its parties

The mandate's `deal` MUST be `sha256(JCS(agreement))` and its transaction ID `sha256(JCS(mandate))`. It MUST name `settlement_params.payer_account` as `from` and the selected option's payee account as `to`, and use the fixed nonce `arkhai.payments.v1`. On a new checkout with a payments service that quotes, its fee MUST be the fee of that service's verified quote for its pre-fee terms; with a service the storefront's configuration asserts issues no quotes, it MUST be the storefront's explicit fee. On an accepted deal it MUST be the fee its stored mandate carries, whatever configuration states. On once-only options it MUST carry one `once` part for the agreed amount and asset; on rate options, one `rate` part charging the agreed per-period amount, preceded by one `once` setup part for `setup_amount` when the option carries one. Every part MUST carry its own authorities.

#### Scenario: A once-only mandate is bound

- **WHEN** buyer and seller derive the mandate of an accepted once-only payments Agreement
- **THEN** both derive the same `deal`, transaction ID, `from` and `to`, with one `once` part for the agreed amount and asset

#### Scenario: A rate mandate is bound

- **WHEN** buyer and seller derive the mandate of an accepted per-period payments Agreement whose amount is one period's price
- **THEN** both derive one `rate` part charging that amount, and no part charging it once or charging a term total
- **AND** a setup-bearing option adds one `once` setup part for `setup_amount` before the rate part

#### Scenario: The fee comes from the quote

- **WHEN** a storefront whose payments service quotes derives the mandate of a new checkout
- **THEN** the mandate's fee is the fee of the verified quote the payments service issued for its pre-fee terms, whatever any configuration states

### Requirement: Seller integration faults are blocked, not retried

A failure caused by the seller's own integration (an authentication or authorization error, an unknown account, missing credentials or servicing configuration, a protocol or schema violation, another transaction ID, or a non-matching Agreement attachment) MUST be `Blocked`: it MUST NOT be retried, and the storefront logs it as an error. While it services an accepted deal the storefront answers 500, and a refund reports the matching `RefundBlocked`. At acceptance, where no deal yet exists, it answers as "Acceptance refusals say whether a retry can help" says.

#### Scenario: The seller's integration fault blocks settlement

- **WHEN** the payments service refuses the seller's credential while a deal settles
- **THEN** the storefront answers 500, records nothing, and logs the fault as an error rather than reporting a retryable outage

## ADDED Requirements

### Requirement: The storefront obtains the fee quote at acceptance and fails closed

When negotiation accepts an Agreement selecting `arkhai.payments.v1` and the storefront's payments service is one that quotes, as it is unless configured otherwise, the VM, bare-metal and API-credit storefronts MUST, after fixing `accepted_at` and before building or recording any acceptance artifact, request the payments service's signed fee quote for the mandate's pre-fee terms as the payee, attesting `floor(accepted_at)` and the option's approval term and naming the accepted Agreement's `buyer` principal as the key that may sign its approval, derive the mandate with the quote's fee, and MUST verify the quote through the payments kit's one fee-quote verifier: its signature and issuer against the configured receipt identities at its issue time, its mode against the configured mode, its terms hash, its fee as the mandate's, its transaction ID as the derived mandate's, the buyer key it names as the Agreement's `buyer` principal, and its attested acceptance and deadline against their own derivation, and that the storefront's account is its payee. The request MUST be made off the event loop, and repeated only as "A quote request is repeated within a stated bound" says. Without a verified quote the storefront MUST refuse the acceptance as "Acceptance refusals say whether a retry can help" says, record nothing, and leave the negotiation open; only a verified quote MAY yield an acceptance. An identical retry at the identical whole-second instant addresses the same deal and the same quote request, so it MAY adopt the quote the payments service first issued for that request, verified afresh and still within its deadline; an attempt at a later instant has a new deal and MUST NOT adopt an earlier attempt's quote. The storefront MUST NOT fall back to a configured fee, `fee_bps` or an explicit one, or treat a failed quote as a service that issues none. Servicing accepted deals, other mechanisms and contact-only listings MUST NOT depend on quoting.

#### Scenario: A quote governs a new paid checkout

- **WHEN** a buyer accepts a paid offer and the payments service issues a quote for its terms
- **THEN** the storefront returns the Agreement and a mandate whose fee is the quote's, and records the acceptance

#### Scenario: The payments service cannot quote

- **WHEN** the payments service is unreachable or answers that quoting is unavailable
- **THEN** the acceptance is refused `payments_fee_quote_unavailable`, nothing is recorded, the negotiation stays open, and accepted deals and contact-only listings continue

#### Scenario: A lost quote response is recovered

- **WHEN** the quote request's response is lost and the storefront repeats the identical request
- **THEN** it receives the original quote, never a new one

#### Scenario: A failed acceptance is retried within the same second

- **WHEN** an acceptance fails after its quote was issued and an identical attempt follows at the same whole-second instant
- **THEN** it may adopt the same quote, verified afresh and within its original deadline, and an attempt at any later instant gets a new deal and quote

#### Scenario: A quote fails verification

- **WHEN** the quote's signature, issuer, mode, terms hash, fee, transaction ID, buyer key, or attested acceptance or deadline does not verify, or it names no buyer key
- **THEN** the acceptance is refused `payments_seller_fault`, nothing is recorded, and the storefront reports a payments integration fault

#### Scenario: The payments service answers with no usable quote

- **WHEN** the quote request is answered with an empty or malformed body, an unknown status, or a signed statement of another kind
- **THEN** the acceptance is refused `payments_seller_fault`, nothing is recorded, and the storefront reports a payments integration fault

#### Scenario: A rate change reaches the same storefront

- **WHEN** the payments service's rate changes and the same storefront, configuration and listing accept a new checkout
- **THEN** the new checkout's mandate carries the new rate, and earlier checkouts keep their quotes

### Requirement: Acceptance refusals say whether a retry can help

A payments acceptance refusal MUST reach every acceptance route, force-accept included, as one mechanism-neutral refusal of the negotiation runtime carrying its code and whether it is retryable. A temporary cause — the payments service unreachable, timing out or losing its answer, a `5xx`, a `429`, its refusal of an acceptance instant its clock has not reached, or an availability code its contract publishes — MUST be answered `503 payments_fee_quote_unavailable`. A seller fault — a refused credential, an unauthorized or unknown account, a protocol violation including an empty, malformed, unknown-status or wrong-kind answer or a quote that does not verify, a missing explicit fee, or any `4xx` not named as a temporary cause or a conflict, an uncoded `404` at the quote route included — MUST be answered `409 payments_seller_fault`, not retried, and logged as an error. A conflict with an explicit fee MUST be answered `409 payments_fee_override_conflict`. The body MUST carry only the code, the listing ID and a fixed hint for the code: no rate, cause or credential. Only temporary causes MAY be retried. These codes are new values on the negotiation routes, and a released buyer MUST treat each as a failed negotiation.

#### Scenario: A temporary failure

- **WHEN** the payments service cannot be reached at acceptance
- **THEN** the route answers `503 payments_fee_quote_unavailable` and records nothing

#### Scenario: A refused credential

- **WHEN** the payments service refuses the storefront's credential at acceptance
- **THEN** the route answers `409 payments_seller_fault` with no cause in the body, and the storefront logs the cause as an error

#### Scenario: An unknown refusal is terminal

- **WHEN** the payments service refuses the quote request with a `4xx` whose code the storefront does not know
- **THEN** the route answers `409 payments_seller_fault`, records nothing, and does not repeat the request

#### Scenario: The quote route is missing

- **WHEN** the quote request is answered with a `404` carrying no contract error code
- **THEN** the route answers `409 payments_seller_fault`, the request is not repeated, the storefront logs that the quote route was not found, and nothing reads the answer as the absence of a quote

#### Scenario: A force-accept is refused

- **WHEN** an administrator force-accepts and the quote conflicts with the explicit fee
- **THEN** the route answers `409 payments_fee_override_conflict` and records no acceptance

#### Scenario: A released buyer is refused

- **WHEN** a released buyer meets any of the three refusals
- **THEN** its negotiation ends as failed and it approves nothing

### Requirement: A quote request is repeated within a stated bound

The storefront MUST repeat a quote request only after a lost answer, a `5xx`, a `429`, or the payments service's `409 acceptance_not_reached`, sending the identical request each time, its attested instant and expected fee unchanged. It MUST pause between attempts, MUST measure the bound on a monotonic clock, MUST start no attempt more than 5 seconds after the first failure, and MUST NOT send at or after the request's own expiry. While the answers remain ones it repeats on and the request has not expired, it MUST make a last attempt at the 5-second bound, cutting short a pause that would run past it. It MUST NOT attest an instant earlier than its acceptance's to satisfy the payments service's clock. When the bound is exhausted on `acceptance_not_reached`, it MUST log an error naming the difference between the clocks, and the refusal the buyer reads MUST carry neither an instant nor a cause.

#### Scenario: The storefront's clock is slightly ahead

- **WHEN** the payments service refuses the request `409 acceptance_not_reached` and its clock reaches the attested instant within the bound
- **THEN** a later identical request is answered with a quote, and the acceptance carries the instant first fixed

#### Scenario: The clock difference is just under the bound

- **WHEN** on a controlled clock the payments service reaches the attested instant just under 5 seconds after the first refusal
- **THEN** the last attempt, at the bound, is answered with a quote and the acceptance records it

#### Scenario: The request expires within the bound

- **WHEN** the request's expiry falls before the 5-second bound and every attempt is refused on a repeatable answer
- **THEN** no attempt is sent at or after the expiry, and nothing is recorded

#### Scenario: The clock difference exceeds the bound

- **WHEN** every attempt within the bound is refused `409 acceptance_not_reached`
- **THEN** the route answers `503 payments_fee_quote_unavailable`, nothing is recorded, and the storefront logs the clock difference as an error

#### Scenario: A brief provider error

- **WHEN** the first attempt is answered `429` or a `5xx` and a later one within the bound succeeds
- **THEN** the acceptance records the quote, and the payments service holds one quote for the deal

### Requirement: A storefront's explicit fee is an expectation the quote must meet

A storefront configured with an explicit fee and a payments service that quotes MUST state that fee as the expected fee of its quote request, and one with none MUST omit it. A repeat after an unknown outcome MUST carry the original request's expected fee unchanged, whatever the configuration states since. A refusal because the applicable rate differs MUST refuse the acceptance `payments_fee_override_conflict`, which is not retryable, recording nothing and leaving the negotiation open; the storefront MUST NOT answer the conflict by requesting a quote for that acceptance without the expected fee or with another. When the payments service answers with a quote it already issued, the storefront MUST verify that quote and then compare its fee with the explicit fee before recording anything, refusing a difference the same way. The storefront's log and stage events MUST name both rates, and the refusal the buyer reads MUST name neither. An accepted deal MUST NOT be compared with an explicit fee.

#### Scenario: The explicit fee matches

- **WHEN** a storefront stating an explicit fee accepts a paid offer and the payments service's applicable rate equals it
- **THEN** the quote is issued at that fee and governs the checkout

#### Scenario: The explicit fee conflicts

- **WHEN** the applicable rate differs from the storefront's explicit fee at a first quote request
- **THEN** the acceptance is refused `payments_fee_override_conflict`, nothing is recorded, the negotiation stays open, and no further request omits or changes the expected fee

#### Scenario: A lost response is repeated with its expectation

- **WHEN** the response to a quote request stating an expected fee is lost
- **THEN** the repeat is the identical request, its expected fee included

#### Scenario: An earlier quote is recovered after a rate change

- **WHEN** a quote was issued at the explicit fee, the rate then changed, and the storefront repeats the identical request
- **THEN** it receives the original quote, verifies it and may adopt it within its original deadline

#### Scenario: A recovered quote differs from the explicit fee

- **WHEN** the payments service answers with a quote already issued at a fee other than the storefront's explicit fee
- **THEN** the acceptance is refused `payments_fee_override_conflict` and nothing is recorded

### Requirement: A payments service without quotes settles at the explicit fee

When a role's configuration asserts that its payments service issues no quotes, the storefront MUST derive a new checkout's mandate with its explicit fee. A buyer so configured that states an explicit fee MUST derive the mandate with it and refuse one that differs before approving. One that states none MUST derive the mandate with the fee the seller's mandate carries, and refuse before approving a mandate that differs in anything else or whose fee is not an integer from 0 to 10000. Either MUST show the buyer the mandate's fee, and whether the buyer's own setting or the seller's statement supplied it, before the approval's first send and before any confirmation the command asks for, which it MUST still ask for. The payments service's own admission MUST decide the approval. Neither MUST request or read a quote, and the storefront MUST NOT record quote evidence. Without an explicit fee the storefront MUST refuse a new paid acceptance `payments_seller_fault`, naming the missing setting to its operator. Settling with a payments service without quotes rests on that service meeting the vendored contract except the quote routes, answering a repeated approval of the same transaction from the original operation and serving the payer a transaction read that says definitely when there is none. The operator's assertion covers these conditions, the payments kit's fixture authority MUST hold them, and an ambiguous answer MUST be failed closed. A buyer's refusal for a differing fee MUST name its own setting. The approval MUST be prepared, recorded and re-sent as any other. No role MUST take this path because a quote failed, was not found, or could not be requested.

#### Scenario: An independent provider issues no quotes

- **WHEN** a storefront and a buyer both configured for a payments service without quotes state the same explicit fee and settle a paid offer
- **THEN** the mandate carries that fee, no quote route is called, and the service's own admission decides the approval

#### Scenario: A response is lost at a provider without quotes

- **WHEN** an approval's response from a service without quotes is lost and the buyer repeats or resumes it
- **THEN** the service answers from the original operation, with exactly one approval and one charge

#### Scenario: A default buyer meets a provider without quotes

- **WHEN** a buyer configured for a service that quotes buys where the service issues none and does not answer the exact `quote_not_found`
- **THEN** it approves nothing and does not infer that the service issues no quotes

#### Scenario: The buyer's fee differs

- **WHEN** the mandate's fee differs from the explicit fee of a buyer configured for a service without quotes
- **THEN** the buyer approves nothing and reports the difference

#### Scenario: The buyer states no fee

- **WHEN** a buyer configured for a service without quotes states no explicit fee and the seller's mandate otherwise equals its own derivation
- **THEN** the buyer is shown the mandate's fee as the seller's statement before it approves, and the approval is sent at that fee only once any confirmation is given

#### Scenario: The seller's mandate differs in more than its fee

- **WHEN** a buyer configured for a service without quotes states no explicit fee and the seller's mandate differs from its derivation in an amount, party, authority or deadline
- **THEN** the buyer approves nothing and reports the difference

#### Scenario: The storefront states no fee

- **WHEN** a storefront configured for a service without quotes states no explicit fee
- **THEN** no new paid acceptance is made, and accepted deals and contact-only listings continue

#### Scenario: A quoting service fails

- **WHEN** a role configured for a service that quotes cannot obtain a quote and also states an explicit fee
- **THEN** no mandate is derived at the explicit fee

### Requirement: The buyer adopts only the verified quote it reads from the payments service

A buyer whose payments service quotes, as it does unless configured otherwise, MUST compute the terms hash of the mandate it derives without its fee, read the quote for that hash from the payments service as the payer, and, when the quote is `active`, verify it through the payments kit's one fee-quote verifier: its signature and issuer against its configured receipt identities at its issue time, its mode, its terms hash and transaction ID against its own derivation, its fee as the mandate's, the buyer key it names as the accepted Agreement's `buyer` principal, its attested acceptance instant, approval term and deadline against that Agreement, and that the buyer's account is its payer. It MUST then approve naming that quote, as "A quoted approval carries its buyer's signature" says. Only when the payments service answers that no quote exists for the terms, its `quote_not_found`, MAY the buyer approve without a quote, which the payments service decides at its own current rate only while its legacy admission admits it, and MUST report a refusal requiring a quote as the seller's storefront needing an upgrade. It MUST refuse, before any new approval, an expired, altered or unrelated quote, reporting an expired one as needing a new checkout, and any other answer — an error, an empty or malformed body, an unknown status, or a statement of another kind — reporting it as a payments integration fault and never approving without a quote on it. The buyer MUST NOT take the fee from configuration. A buyer stating an explicit fee MUST also refuse, before any new approval, a mandate whose fee differs from it, whether a quote was adopted or none exists for the terms; a resume of a recorded approval MUST NOT compare it.

#### Scenario: A verified quote is adopted

- **WHEN** the quote read for the mandate's terms is active and verifies, and the mandate carries its fee
- **THEN** the buyer approves the mandate naming the quote

#### Scenario: An earlier quote is used just before its deadline across a rate change

- **WHEN** the rate changed after the quote was issued and the buyer approves just before the quote's deadline
- **THEN** the approval is admitted at the quoted fee

#### Scenario: A quote is used at its deadline

- **WHEN** the buyer reads the quote at or after its deadline
- **THEN** the quote is `expired`, no approval is sent, and the buyer reports that a new checkout is needed

#### Scenario: An altered or unrelated quote is refused

- **WHEN** the quote's signature fails, or its terms, transaction ID, fee, buyer key or attested acceptance differ from the buyer's derivation
- **THEN** the buyer approves nothing and reports the quote as refused

#### Scenario: The buyer's explicit fee differs

- **WHEN** a buyer stating an explicit fee meets a mandate at another fee, its quote verified or not found
- **THEN** the buyer approves nothing and reports the difference

#### Scenario: An older storefront issued no quote

- **WHEN** no quote exists for the mandate's terms
- **THEN** the buyer approves without a quote, admitted only while the payments service's legacy admission admits it, and reports the storefront as needing an upgrade once it does not

#### Scenario: The quote read answers with no usable quote

- **WHEN** the quote read fails, or answers with an empty or malformed body, an unknown status, or a statement of another kind
- **THEN** the buyer approves nothing, with or without a quote, and reports a payments integration fault

### Requirement: A quoted approval carries its buyer's signature

An approval that names a fee quote MUST carry a statement signed by the marketplace principal the accepted Agreement names as its `buyer`, over the exact transaction ID, the quote, the payments service's identity and mode, and the one account that may submit it, under a protocol tag no other message uses. The payments kit MUST build and sign it with the signer the buyer composition supplies, only after the buyer's checks of the Agreement, the mandate and the quote and any confirmation the command asks for, and MUST prepare, record and send nothing when the signer is not that principal or not the key the quote names. The VM, bare-metal and API-credit buyers MUST name the paying account as the submitter and send the approval under the payer's own payments credential, which alone authorizes the debit: the statement MUST NOT be treated as permission to debit. The statement MUST be part of the prepared request's body, so every retry, resume and successor sends it unchanged and signs nothing again. An approval naming a quote MUST NOT be sent without the statement, and a buyer that cannot sign for a quote MUST NOT approve without one. An approval naming no quote, admitted by the payments service's legacy admission or by a service that issues no quotes, MUST carry none.

SCM relies on the payments service to refuse, before anything is held, a quoted approval whose statement is missing, invalid, signed by another key than the quote names or submitted by another account than it names; the payments kit's fixture authority MUST hold the same rule.

#### Scenario: A quoted approval is signed

- **WHEN** a buyer whose signer is the Agreement's `buyer` principal approves a verified quote
- **THEN** the approval carries its statement over that transaction, quote, service, mode and paying account, the payer's credential authenticates the request, and the deal has one approval

#### Scenario: The signer is not the Agreement's buyer

- **WHEN** the signer supplied for a new quoted approval is not the principal the Agreement and the quote name
- **THEN** nothing is prepared, recorded or sent, with or without a quote

#### Scenario: The statement is missing, altered or another key's

- **WHEN** the payments service receives an approval naming a quote with no statement, an altered one, or one signed by a key the quote does not name
- **THEN** it refuses the approval, holds nothing, and the buyer reports the refusal with no successor and no quote-less approval

#### Scenario: A signed approval is recovered

- **WHEN** a recorded quoted approval is re-sent, by a retry, a resume or its successor
- **THEN** its body carries the statement first signed, byte for byte, and no signer is asked for another

#### Scenario: An older storefront's checkout is approved

- **WHEN** an upgraded buyer approves a checkout whose terms have no quote, while legacy admission is on
- **THEN** the approval carries no statement and is decided by that admission at the service's current rate

### Requirement: An unrelated account cannot block a quoted deal

SCM relies on the payments service for these rules, and the payments kit's fixture authority MUST hold them: a fee quote reserves nothing; one payee has at most one quote for a deal, returned to an identical request and refused to one with other terms, another payer or another buyer key; and one payer, payee and deal have at most one approval in effect, whatever keys, submitters or routes name it. A quote or approval between other accounts under the same deal MUST NOT refuse, replace or satisfy theirs. Neither the storefront nor the buyer MUST treat an approval as payment of an accepted Agreement unless it is the exact transaction derived from that Agreement and its signed receipt names that Agreement's payer and payee accounts.

#### Scenario: Another account quotes or approves the same deal

- **WHEN** an unrelated account creates a quote, or a quote-less approval during legacy admission, naming the deal of an accepted Agreement
- **THEN** that Agreement's own payer and payee can still quote and approve it once

#### Scenario: The seller names a second payer or key

- **WHEN** a payee that holds a quote for a deal requests another for the same deal with another payer, buyer key or terms
- **THEN** the request is refused and the first quote stands

#### Scenario: Another account's payment is not this Agreement's

- **WHEN** an approval between other accounts names the deal of an accepted Agreement
- **THEN** neither party takes it as that Agreement's payment, and nothing is delivered for it

### Requirement: A payment approval keeps one operation identity

Every approval of an `arkhai.payments.v1` mandate, quoted or not, MUST carry the operation key `approve-<transaction_id>`, except the one successor "A void approval has at most one successor" admits. The buyer MUST prepare the approval as one immutable request — which attempt it is, original or successor, its mandate's transaction ID, its operation key, its exact encoded body, and the payments authority it is prepared for, the configured service origin, service identity and mode — and record it before its first send; every send, the first included, MUST send that prepared request's body unchanged through the payments kit's one operation for sending a prepared request, never a body built again. Every retry and resume of a recorded request with no recorded successor MUST re-send exactly that request under the same key, whatever the configuration now states of the request and without re-checking the quote's status, so the payments service reconciles it with the original operation, and MUST send it only to the recorded authority: when the configured service origin or mode differs from it, or its service identity is no longer among the configured receipt identities (a retiring identity still is), the buyer MUST refuse before any send, naming the recorded authority, so the operator can restore it and resume. A buyer MUST NOT answer an uncertain outcome by starting another operation. Before a resume re-sends a recorded request, it MUST check that the request's mandate and transaction ID are those of the run's recorded settlement data and that the accepted Agreement binds that data, and otherwise MUST refuse before any send. A run whose recorded requests are malformed or in conflict MUST send nothing. Only one command at a time MUST read, record and send for a run: a fresh VM or API-credit buy holds the run from before its acceptance is logged until its settlement returns, a settlement resume (`settle`, or the settlement step of `buy --from`) from loading the run until it ends, and a bare-metal buy from preparing its approval through its last send. A settlement resume, or a bare-metal payment step, on a run another command holds MUST be refused at once, naming the run, having recorded no approval and sent none, and MAY be run again once the run is released. A run with no recorded request MUST NOT be assumed unsent. Before any new approval its resume MUST read the transaction for the accepted mandate's ID as payer, at the run's recorded authority when it has one and otherwise at the configured trusted service, and adopt it without sending when its signed snapshot verifies exactly against the accepted Agreement, mandate, parties, transaction ID and configured mode; it MUST NOT adopt on a known change of service, a conflict over the authority or an ambiguity. It MAY approve anew, through the checks of a new approval, only after a definite not-found from the run's recorded authority. On an ambiguous or unreadable answer, a snapshot that does not verify, another provider, a configured service that is not the recorded one, or a not-found where no authority is recorded, it MUST hold, sending nothing and not suggesting a new checkout. The buyer MUST record its configured authority in the run log before it logs an acceptance; nothing else, an operator's statement included, proves a run's authority, so a run without that record MUST NOT approve anew. A held run's log MUST be kept as written, and the refusal MUST name the run, its transaction ID and its approval deadline. A refusal of a recorded request as a reused key MUST be reported naming the conflict, never re-sent under another key. No reader MUST derive a transaction ID or an attempt from a key's text: each is recorded, and checked with the key against the body's mandate.

#### Scenario: A retry recovers the original operation

- **WHEN** an approval is retried after an unknown outcome
- **THEN** it carries the same key and body, and the payments service answers from the original operation, with exactly one approval and one settlement

#### Scenario: The attachment policy changed between attempts

- **WHEN** a buyer's `attach_agreement` policy changed after the first attempt and the run is resumed
- **THEN** it re-sends the recorded request, unchanged, under the same key, and the payments service answers from the original operation

#### Scenario: A resume finds the quote expired

- **WHEN** a run whose approval request was recorded is resumed after the quote's deadline
- **THEN** it re-sends the recorded request under the same key without refusing it locally, and reports the original operation's outcome, or the payments service's refusal of an approval that never reached it, with no new quote and no second operation

#### Scenario: The payments service changed before a resume

- **WHEN** a run whose approval request was recorded is resumed after the buyer's configured service origin or mode changed, or its recorded service identity was removed from the configured receipt identities
- **THEN** it sends nothing, and refuses naming the recorded authority; resumed again once the configuration names that authority, it re-sends the recorded request there and recovers the original operation

#### Scenario: A resume overlaps the buy or another resume

- **WHEN** a run is resumed while its fresh buy or another resume of it holds it
- **THEN** the second command is refused naming the run, having recorded no approval and sent none, and a resume after the run is released recovers the original operation

#### Scenario: The recorded approval is not the accepted Agreement's

- **WHEN** a recorded request's mandate or transaction ID differs from the run's recorded settlement data, or the accepted Agreement does not bind that data
- **THEN** the resume sends nothing and refuses

#### Scenario: The recorded requests are unsound

- **WHEN** a run's recorded approval requests are malformed or differ from one another
- **THEN** a resume sends nothing and refuses, naming the fault

#### Scenario: A released run's approval is found

- **WHEN** a run a released buyer wrote is resumed and the transaction read at the configured trusted service finds its transaction, which verifies exactly
- **THEN** it is adopted, no approval is sent, and the run goes on to commit

#### Scenario: A released run's approval is not found

- **WHEN** a run with no recorded authority is resumed and no transaction is found
- **THEN** it keeps the run log, sends nothing, reports the run held with its transaction ID and approval deadline, and does not suggest a new checkout

#### Scenario: An unsent run proves its authority

- **WHEN** a run that recorded its authority but no request is resumed there and the service definitely has no such transaction
- **THEN** it approves through the checks of a new approval

#### Scenario: The logged request is the sent request

- **WHEN** a buyer sends an approval for the first time
- **THEN** the body it sends is the recorded prepared request's, byte for byte

### Requirement: A void approval has at most one successor

A buyer MUST prepare another approval request for a run only as the one successor to its recorded original, and only when: the recorded authority answered that original with the payments contract's exact terminal `approval_timeout`, over the client's verified connection and the payer's credential, the answer's own signature or binding verified where the contract gives one; the payer's transaction read at that authority then answered a definite not-found; the configured service is still the recorded origin and mode, with the recorded identity still among the configured receipt identities; the mandate's deadline has not passed; and the run records no successor. A lost or unreadable answer, a gateway's timeout, an untyped `5xx`, a pending answer, a conflict, an expiry, and any other refusal MUST NOT admit one. The successor MUST carry the original's exact body and authority, so its mandate, quote, signed statement, parties and transaction, under the key `approve-successor-<transaction_id>`, and MUST be recorded as a successor before its first send, leaving the original's record as written. No run MUST ever have a third key.

After an `approval_timeout`, and on a `deal_already_approved` answer to either request, the buyer MUST read the transaction and adopt it only when its signed snapshot verifies exactly, as "A payment approval keeps one operation identity" says; on any answer but a definite not-found it MUST hold. A resume that finds a recorded successor MUST read the transaction first, adopt a verified one, re-send the successor's recorded request only on a definite not-found, and otherwise hold; it MUST NOT re-send the original. When the successor is itself answered `approval_timeout`, the run MUST be held after that read, reporting the run, its transaction ID and its approval deadline, and a later resume MUST use no other key. A recorded successor with no original before it, one whose body or authority is not the original's, or two that differ MUST send nothing. A successor rests on the payments service keeping at most one approval in effect for a transaction, whatever keys name it, which SCM relies on the service for; the payments kit's fixture authority MUST hold the same rule.

#### Scenario: The payments service times out an approval

- **WHEN** the recorded authority answers the original request `approval_timeout`, its transaction read is a definite not-found, and the mandate's deadline has not passed
- **THEN** the buyer records one successor with the original's body and authority under the successor key, sends it, and the deal has one approval and one charge

#### Scenario: The outcome is not a terminal timeout

- **WHEN** an approval's answer is lost, pending, a gateway's timeout, a reused-key conflict, an expiry or an unknown refusal
- **THEN** no successor is prepared, and only the original request is ever re-sent

#### Scenario: The first approval took effect late

- **WHEN** the original was answered `approval_timeout` and the transaction read, or a `deal_already_approved` answer to the successor and the read after it, finds a transaction that verifies exactly
- **THEN** it is adopted, and the run goes on to commit with one charge

#### Scenario: The late approval does not verify

- **WHEN** an answer is `deal_already_approved` and the transaction read is ambiguous or its snapshot does not verify
- **THEN** the run is held and nothing more is sent

#### Scenario: The successor times out too

- **WHEN** the successor is answered `approval_timeout` and no approval is found
- **THEN** the run is held with its transaction ID and approval deadline reported, and no third key is ever used

#### Scenario: The buyer stops before the successor is sent

- **WHEN** a run is resumed after its successor was recorded and before it was answered
- **THEN** it reads the transaction, and on a definite not-found sends the recorded successor's bytes under the successor key

#### Scenario: The timeout arrives at the deadline

- **WHEN** the original is answered `approval_timeout` and the mandate's deadline has passed
- **THEN** no successor is prepared, a transaction that verifies is still adopted, and otherwise the buyer reports the approval as expired

#### Scenario: The recorded issuer is no longer trusted

- **WHEN** the original was answered `approval_timeout` and the recorded service identity has left the configured receipt identities
- **THEN** no successor is prepared or sent, and the refusal names the recorded authority

### Requirement: The storefront retains the signed fee quote

The storefront MUST record the signed quote that governs an acceptance, keyed by negotiation ID and terms hash with its transaction ID and deadline, only once the quote has verified and before the acceptance is recorded, in a table `kit/arkhai-payments` contributes to each payments storefront's migration chain. An acceptance that fails after the row is written records no acceptance, and such a row MUST NOT be treated as establishing an accepted checkout: a checkout's quote is the row matching an acceptance the negotiation recorded. A second record under one negotiation ID and terms hash MUST hold the same quote or none: a different quote MUST be refused as a payments integration fault, the acceptance refused, and the first record left as it was. The table MUST be pruned by its configured retention, counted from each quote's deadline, `indefinite` by default, keeping every row when it is; rows of acceptances that were not recorded follow the same retention. It MUST NOT change the stored or returned `settlement_data`, which remains the mandate and its transaction ID.

#### Scenario: An accepted checkout has its quote

- **WHEN** a paid checkout's acceptance is recorded
- **THEN** the storefront holds the signed quote whose fee its mandate carries, and its `settlement_data` is unchanged in shape

#### Scenario: A different quote is answered for recorded terms

- **WHEN** the payments service answers a quote differing from the one already recorded for the negotiation and terms hash
- **THEN** the acceptance is refused `payments_seller_fault`, a payments integration fault is reported, and the recorded quote is unchanged

#### Scenario: An acceptance fails after its quote was recorded

- **WHEN** a paid acceptance's quote verified and was recorded, and the acceptance then fails to be recorded
- **THEN** the negotiation records no acceptance, and the quote's row establishes no accepted checkout

#### Scenario: Quote evidence is kept by default

- **WHEN** a storefront's quote retention is not configured
- **THEN** every recorded quote is kept, and a configured finite retention prunes only rows whose deadline is older than it

### Requirement: Accepted deals keep the fee they were accepted at

An accepted deal, with or without a quote, MUST keep the fee its stored mandate carries through stops, refunds, reversals and disputes, whatever the payments service's rate or any configuration states since.

#### Scenario: The rate changes after acceptance

- **WHEN** the payments service's rate changes after a deal was accepted
- **THEN** the deal's later lifecycle actions verify against its stored mandate's fee
