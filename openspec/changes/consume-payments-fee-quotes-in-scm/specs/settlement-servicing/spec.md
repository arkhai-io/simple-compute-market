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

When negotiation accepts an Agreement selecting `arkhai.payments.v1`, the VM, bare-metal and API-credit storefronts MUST, after fixing `accepted_at` and before building or recording any acceptance artifact, request the payments service's signed fee quote for the mandate's pre-fee terms as the payee, attesting `floor(accepted_at)` and the option's approval term, and MUST verify its signature against the configured receipt identities at its issue time, its terms hash, and its attested acceptance and deadline against their own derivation. The request MUST be made off the event loop, and an unknown outcome MAY be repeated as the identical request within a stated bound. Without a valid quote the storefront MUST refuse the acceptance with the retryable refusal `payments_fee_quote_unavailable`, record nothing, and leave the negotiation open. The storefront MUST NOT fall back to a configured fee. Servicing accepted deals, other mechanisms and contact-only listings MUST NOT depend on quoting.

#### Scenario: A quote governs a new paid checkout

- **WHEN** a buyer accepts a paid offer and the payments service issues a quote for its terms
- **THEN** the storefront returns the Agreement and a mandate whose fee is the quote's, and records the acceptance

#### Scenario: The payments service cannot quote

- **WHEN** the payments service is unreachable, refuses the quote, or answers that quoting is unavailable
- **THEN** the acceptance is refused `payments_fee_quote_unavailable`, nothing is recorded, the negotiation stays open, and accepted deals and contact-only listings continue

#### Scenario: A lost quote response is recovered

- **WHEN** the quote request's response is lost and the storefront repeats the identical request
- **THEN** it receives the original quote, never a new one

#### Scenario: A quote fails verification

- **WHEN** the quote's signature, terms hash, or attested acceptance or deadline does not verify
- **THEN** the acceptance is refused, nothing is recorded, and the storefront reports a payments integration fault

#### Scenario: A rate change reaches the same storefront

- **WHEN** the payments service's rate changes and the same storefront, configuration and listing accept a new checkout
- **THEN** the new checkout's mandate carries the new rate, and earlier checkouts keep their quotes

### Requirement: The buyer adopts only the verified quote it reads from the payments service

The buyer MUST compute the terms hash of the mandate it derives without its fee, read the quote for that hash from the payments service as the payer, and, when the quote is `active`, verify its signature against its configured receipt identities at its issue time, its mode, its terms hash and transaction ID against its own derivation, and its attested acceptance instant, approval term and deadline against the accepted Agreement; the mandate's fee MUST equal the quote's. It MUST then approve naming that quote. When no quote exists for the terms, the buyer MAY approve without a quote, which the payments service decides at its own current rate only while its legacy admission admits it, and MUST report a refusal requiring a quote as the seller's storefront needing an upgrade. It MUST refuse, before any approval, an expired, altered or unrelated quote, reporting an expired one as needing a new checkout. The buyer MUST NOT trust a configured fee.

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

### Requirement: A payment approval keeps one operation identity

Every approval of an `arkhai.payments.v1` mandate, quoted or not, MUST carry the operation key `approve-<transaction_id>`, and every retry and resume MUST re-send the identical approval under it. A retry whose request changed MUST be reported as refused naming the change, never re-sent under another key.

#### Scenario: A retry recovers the original operation

- **WHEN** an approval is retried after an unknown outcome
- **THEN** it carries the same key and body, and the payments service answers from the original operation, with exactly one approval and one settlement

#### Scenario: The attachment policy changed between attempts

- **WHEN** a buyer's `attach_agreement` policy changed after the first attempt and the payments service refuses the retry as a reused key
- **THEN** the buyer reports the refusal naming the changed request and sends no approval under another key

### Requirement: The storefront retains the signed fee quote

The storefront MUST record the signed quote that governs an acceptance, keyed by negotiation ID and terms hash with its transaction ID, before the acceptance is recorded, in a table `kit/arkhai-payments` contributes to each payments storefront's migration chain. It MUST NOT change the stored or returned `settlement_data`, which remains the mandate and its transaction ID.

#### Scenario: An accepted checkout has its quote

- **WHEN** a paid checkout's acceptance is recorded
- **THEN** the storefront holds the signed quote whose fee its mandate carries, and its `settlement_data` is unchanged in shape

### Requirement: Accepted deals keep the fee they were accepted at

An accepted deal, with or without a quote, MUST keep the fee its stored mandate carries through stops, refunds, reversals and disputes, whatever the payments service's rate or any configuration states since.

#### Scenario: The rate changes after acceptance

- **WHEN** the payments service's rate changes after a deal was accepted
- **THEN** the deal's later lifecycle actions verify against its stored mandate's fee
