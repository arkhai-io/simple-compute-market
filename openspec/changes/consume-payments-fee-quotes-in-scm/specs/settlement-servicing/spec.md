## MODIFIED Requirements

### Requirement: The mandate binds the deal and its parties

The mandate's `deal` MUST be `sha256(JCS(agreement))` and its transaction ID `sha256(JCS(mandate))`. It MUST name `settlement_params.payer_account` as `from` and the selected option's payee account as `to`, and use the fixed nonce `arkhai.payments.v1`. Its fee MUST be the fee of the payments service's verified quote for its pre-fee terms on a new checkout, and the fee its stored mandate carries on an accepted deal; no party MUST derive it from configuration. On once-only options it MUST carry one `once` part for the agreed amount and asset; on rate options, one `rate` part charging the agreed per-period amount, preceded by one `once` setup part for `setup_amount` when the option carries one. Every part MUST carry its own authorities.

#### Scenario: A once-only mandate is bound

- **WHEN** buyer and seller derive the mandate of an accepted once-only payments Agreement
- **THEN** both derive the same `deal`, transaction ID, `from` and `to`, with one `once` part for the agreed amount and asset

#### Scenario: A rate mandate is bound

- **WHEN** buyer and seller derive the mandate of an accepted per-period payments Agreement whose amount is one period's price
- **THEN** both derive one `rate` part charging that amount, and no part charging it once or charging a term total
- **AND** a setup-bearing option adds one `once` setup part for `setup_amount` before the rate part

#### Scenario: The fee comes from the quote

- **WHEN** a storefront derives the mandate of a new checkout
- **THEN** the mandate's fee is the fee of the verified quote the payments service issued for its pre-fee terms, whatever any configuration states

## ADDED Requirements

### Requirement: The storefront obtains the fee quote at acceptance and fails closed

When negotiation accepts an Agreement selecting `arkhai.payments.v1`, the VM, bare-metal and API-credit storefronts MUST, after fixing `accepted_at` and before building or recording any acceptance artifact, request the payments service's signed fee quote for the mandate's pre-fee terms as the payee, attesting `floor(accepted_at)` and the option's approval term, derive the mandate with the quote's fee, and MUST verify the quote through the payments kit's one fee-quote verifier: its signature and issuer against the configured receipt identities at its issue time, its mode against the configured mode, its terms hash, its fee as the mandate's, its transaction ID as the derived mandate's, and its attested acceptance and deadline against their own derivation, and that the storefront's account is its payee. The request MUST be made off the event loop, and an unknown outcome MAY be repeated as the identical request within a stated bound. Without a valid quote — the service unreachable, a refusal, an empty, malformed, unknown-status or wrong-kind answer, or a quote that does not verify — the storefront MUST refuse the acceptance with the retryable refusal `payments_fee_quote_unavailable`, record nothing, and leave the negotiation open; only a verified quote MAY yield an acceptance. An identical retry at the identical whole-second instant addresses the same deal and the same quote request, so it MAY adopt the quote the payments service first issued for that request, verified afresh and still within its deadline; an attempt at a later instant has a new deal and MUST NOT adopt an earlier attempt's quote. The storefront MUST NOT fall back to a configured fee. Servicing accepted deals, other mechanisms and contact-only listings MUST NOT depend on quoting.

#### Scenario: A quote governs a new paid checkout

- **WHEN** a buyer accepts a paid offer and the payments service issues a quote for its terms
- **THEN** the storefront returns the Agreement and a mandate whose fee is the quote's, and records the acceptance

#### Scenario: The payments service cannot quote

- **WHEN** the payments service is unreachable, refuses the quote, or answers that quoting is unavailable
- **THEN** the acceptance is refused `payments_fee_quote_unavailable`, nothing is recorded, the negotiation stays open, and accepted deals and contact-only listings continue

#### Scenario: A lost quote response is recovered

- **WHEN** the quote request's response is lost and the storefront repeats the identical request
- **THEN** it receives the original quote, never a new one

#### Scenario: A failed acceptance is retried within the same second

- **WHEN** an acceptance fails after its quote was issued and an identical attempt follows at the same whole-second instant
- **THEN** it may adopt the same quote, verified afresh and within its original deadline, and an attempt at any later instant gets a new deal and quote

#### Scenario: A quote fails verification

- **WHEN** the quote's signature, issuer, mode, terms hash, fee, transaction ID, or attested acceptance or deadline does not verify
- **THEN** the acceptance is refused, nothing is recorded, and the storefront reports a payments integration fault

#### Scenario: The payments service answers with no usable quote

- **WHEN** the quote request is answered with an empty or malformed body, an unknown status, or a signed statement of another kind
- **THEN** the acceptance is refused `payments_fee_quote_unavailable`, nothing is recorded, and the storefront reports a payments integration fault

#### Scenario: A rate change reaches the same storefront

- **WHEN** the payments service's rate changes and the same storefront, configuration and listing accept a new checkout
- **THEN** the new checkout's mandate carries the new rate, and earlier checkouts keep their quotes

### Requirement: The buyer adopts only the verified quote it reads from the payments service

The buyer MUST compute the terms hash of the mandate it derives without its fee, read the quote for that hash from the payments service as the payer, and, when the quote is `active`, verify it through the payments kit's one fee-quote verifier: its signature and issuer against its configured receipt identities at its issue time, its mode, its terms hash and transaction ID against its own derivation, its fee as the mandate's, its attested acceptance instant, approval term and deadline against the accepted Agreement, and that the buyer's account is its payer. It MUST then approve naming that quote. Only when the payments service answers that no quote exists for the terms, its `quote_not_found`, MAY the buyer approve without a quote, which the payments service decides at its own current rate only while its legacy admission admits it, and MUST report a refusal requiring a quote as the seller's storefront needing an upgrade. It MUST refuse, before any new approval, an expired, altered or unrelated quote, reporting an expired one as needing a new checkout, and any other answer — an error, an empty or malformed body, an unknown status, or a statement of another kind — reporting it as a payments integration fault and never approving without a quote on it. The buyer MUST NOT trust a configured fee.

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

- **WHEN** the quote's signature fails, or its terms, transaction ID, fee or attested acceptance differ from the buyer's derivation
- **THEN** the buyer approves nothing and reports the quote as refused

#### Scenario: An older storefront issued no quote

- **WHEN** no quote exists for the mandate's terms
- **THEN** the buyer approves without a quote, admitted only while the payments service's legacy admission admits it, and reports the storefront as needing an upgrade once it does not

#### Scenario: The quote read answers with no usable quote

- **WHEN** the quote read fails, or answers with an empty or malformed body, an unknown status, or a statement of another kind
- **THEN** the buyer approves nothing, with or without a quote, and reports a payments integration fault

### Requirement: A payment approval keeps one operation identity

Every approval of an `arkhai.payments.v1` mandate, quoted or not, MUST carry the operation key `approve-<transaction_id>`. The buyer MUST prepare the approval as one immutable request — its operation key, its exact encoded body, and the payments authority it is prepared for, the configured service origin, service identity and mode — and record it before its first send; every send, the first included, MUST send that prepared request's body unchanged through the payments kit's one operation for sending a prepared request, never a body built again. Every retry and resume of a recorded request MUST re-send exactly that request under the same key, whatever the configuration now states of the request and without re-checking the quote's status, so the payments service reconciles it with the original operation, and MUST send it only to the recorded authority: when the configured service origin or mode differs from it, or its service identity is no longer among the configured receipt identities (a retiring identity still is), the buyer MUST refuse before any send, naming the recorded authority, so the operator can restore it and resume. A buyer MUST NOT answer an uncertain outcome by starting another operation. Before a resume re-sends a recorded request, it MUST check that the request's mandate and transaction ID are those of the run's recorded settlement data and that the accepted Agreement binds that data, and otherwise MUST refuse before any send. A run whose recorded requests are malformed or in conflict MUST send nothing. Only one command at a time MUST read, record and send for a run: a fresh VM or API-credit buy holds the run from before its acceptance is logged until its settlement returns, a settlement resume (`settle`, or the settlement step of `buy --from`) from loading the run until it ends, and a bare-metal buy from preparing its approval through its last send. A settlement resume, or a bare-metal payment step, on a run another command holds MUST be refused at once, naming the run, having recorded no approval and sent none, and MAY be run again once the run is released. A run with no recorded request has sent none and approves as a new approval. A refusal of a recorded request as a reused key MUST be reported naming the conflict, never re-sent under another key.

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

#### Scenario: The logged request is the sent request

- **WHEN** a buyer sends an approval for the first time
- **THEN** the body it sends is the recorded prepared request's, byte for byte

### Requirement: The storefront retains the signed fee quote

The storefront MUST record the signed quote that governs an acceptance, keyed by negotiation ID and terms hash with its transaction ID and deadline, only once the quote has verified and before the acceptance is recorded, in a table `kit/arkhai-payments` contributes to each payments storefront's migration chain. An acceptance that fails after the row is written records no acceptance, and such a row MUST NOT be treated as establishing an accepted checkout: a checkout's quote is the row matching an acceptance the negotiation recorded. A second record under one negotiation ID and terms hash MUST hold the same quote or none: a different quote MUST be refused as a payments integration fault, the acceptance refused, and the first record left as it was. The table MUST be pruned by its configured retention, counted from each quote's deadline, `indefinite` by default, keeping every row when it is; rows of acceptances that were not recorded follow the same retention. It MUST NOT change the stored or returned `settlement_data`, which remains the mandate and its transaction ID.

#### Scenario: An accepted checkout has its quote

- **WHEN** a paid checkout's acceptance is recorded
- **THEN** the storefront holds the signed quote whose fee its mandate carries, and its `settlement_data` is unchanged in shape

#### Scenario: A different quote is answered for recorded terms

- **WHEN** the payments service answers a quote differing from the one already recorded for the negotiation and terms hash
- **THEN** the acceptance is refused `payments_fee_quote_unavailable`, a payments integration fault is reported, and the recorded quote is unchanged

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
