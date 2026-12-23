## ADDED Requirements

### Requirement: Payment buyers record the verified fee quote and resume under one operation

VM, bare-metal and API-credit buyers selecting `arkhai.payments.v1` MUST append to the run log, before the approval's first send, the signed fee quote they read from the payments service, its status, its terms hash, and the prepared approval request — which attempt it is, its transaction ID, its operation key, its exact body, with the buyer's signed statement when it names a quote, and the payments authority it is prepared for, the configured service origin, service identity and mode — beside the accepted Agreement bytes and `settlement_data` the run log already holds, or the finding that no quote exists for the terms, or that the buyer's payments service is configured as issuing none, with the mandate's fee and whether the buyer's own setting or the seller's statement supplied it. A resumed run that finds a recorded approval request, and no successor to it, MUST re-send exactly that request under the same operation key, derived from the transaction ID, through the payments kit's operation for sending a prepared request, whatever its configuration now states of the request and without refusing it for the quote's status, and only to the recorded authority: when the configured service origin or mode differs, or the recorded service identity is no longer among the configured receipt identities (a retiring identity still is), it MUST refuse before any send, naming the recorded authority. It MUST NOT mint another key or start another operation, except the one successor `settlement-servicing`'s "A void approval has at most one successor" admits, which it MUST append to the run log in an event of its own before that request's first send, leaving the original's event as written. It MUST NOT read a newer quote for the same terms in place of the recorded one, or renegotiate. Each buyer MUST sign a quoted approval with the signer of the principal its run recorded, as `settlement-servicing`'s "A quoted approval carries its buyer's signature" says, and a resume of a recorded request MUST sign nothing. VM and API-credit buyers MUST record their configured payments authority in the run log before they log an acceptance. A resumed run with no recorded request MUST NOT be assumed unsent: it adopts a verified existing transaction, read at its recorded authority or, when it records none, at the configured trusted service; it approves anew only after a definite not-found at its recorded authority, and otherwise holds, keeping its log, as `settlement-servicing`'s "A payment approval keeps one operation identity" says. A resume MUST refuse before any send when the run's recorded requests are malformed or in conflict, or when the recorded request is not the one the accepted Agreement and recorded `settlement_data` bind. Only one command at a time MUST read, record and send a run's approval: a fresh VM or API-credit buy holds the run from before its acceptance is logged until its settlement returns, a settlement resume (`settle`, or the settlement step of `buy --from`) from loading the run until it ends, and a bare-metal buy from preparing its approval through its last send. A settlement resume, or a bare-metal payment step, on a held run is refused at once naming the run.

#### Scenario: A quoted approval's response is lost

- **WHEN** a VM or API-credit run that approved a quoted mandate is resumed after the approval response was lost
- **THEN** it re-sends the same approval under the same operation key and recovers the original operation's receipt, pending state or terminal outcome, with no second charge

#### Scenario: A run is resumed after the quote expired

- **WHEN** a run whose approval reached the payments service is resumed after its quote's deadline
- **THEN** it re-sends the recorded request under the same key, recovers that approval's outcome, and does not ask for, or approve with, a new quote

#### Scenario: A run is resumed after its configuration changed

- **WHEN** a run whose approval request was recorded is resumed after the buyer's `attach_agreement` policy changed
- **THEN** it re-sends the recorded request unchanged, not one built from the current configuration

#### Scenario: A run is resumed after its payments service changed

- **WHEN** a VM or API-credit run whose approval request was recorded is resumed after its configured service origin or mode changed, or its recorded service identity was removed from the configured receipt identities
- **THEN** it sends nothing and refuses naming the recorded authority, so no operation starts at a service that never received the request

#### Scenario: A run is resumed while its buy is still approving

- **WHEN** a VM or API-credit run is resumed after its acceptance was logged and before its fresh buy sent its approval
- **THEN** the resume is refused naming the run, the buy records and sends the one request, and a resume after the buy releases the run recovers that operation

#### Scenario: A run with no recorded request is resumed

- **WHEN** a VM or API-credit run with no recorded request is resumed and the answer about its transaction is ambiguous, or no transaction is found and it records no authority
- **THEN** it holds, sends nothing and does not suggest a new checkout

#### Scenario: A timed-out approval gets its successor

- **WHEN** a buyer's recorded approval is answered with the payments service's terminal timeout and no transaction exists
- **THEN** the run log holds the original request unchanged and one successor, recorded before it was first sent, with the same body and authority and each marked with its attempt

#### Scenario: A run with a successor is resumed

- **WHEN** a VM or API-credit run whose log holds a successor is resumed
- **THEN** it adopts a verified existing transaction, or on a definite not-found re-sends the successor, and never sends the original or a third request

#### Scenario: A run's records are unsound

- **WHEN** a run whose recorded requests are malformed or in conflict, or do not match the accepted Agreement, or whose successor has no original or differs from it in body or authority, is resumed
- **THEN** it sends nothing and refuses

#### Scenario: A run's signer is recovered for a new approval

- **WHEN** a VM or API-credit run whose service definitely has no transaction at its recorded authority approves anew after its buyer profile rotated
- **THEN** it signs with the principal its run recorded, and approves nothing when that signer cannot be recovered

#### Scenario: The run log holds the quote

- **WHEN** a buyer approves a quoted mandate
- **THEN** its run log holds the signed quote, its status, its terms hash, and the prepared approval request with its operation key, its exact body and its authority, recorded before the approval request was first sent

#### Scenario: The payments service issues no quotes

- **WHEN** a buyer configured for a payments service without quotes approves
- **THEN** the run log holds that finding, the mandate's fee with its source, and the prepared approval request before the first send, and a resume re-sends that request to its recorded authority whatever the settings state since
