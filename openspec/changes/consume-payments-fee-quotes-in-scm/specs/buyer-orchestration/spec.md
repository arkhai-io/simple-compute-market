## ADDED Requirements

### Requirement: Payment buyers record the verified fee quote and resume under one operation

VM, bare-metal and API-credit buyers selecting `arkhai.payments.v1` MUST append to the run log, before the approval's first send, the signed fee quote they read from the payments service, its status, its terms hash, the approval's operation key and the exact approval request, beside the accepted Agreement bytes and `settlement_data` the run log already holds, or the finding that no quote exists for the terms. A resumed run that finds a recorded approval request MUST re-send exactly that request under the same operation key, derived from the transaction ID, whatever its configuration now states and without refusing it for the quote's status, and MUST NOT mint another key, start another operation, read a newer quote for the same terms in place of the recorded one, or renegotiate. A resumed run with no recorded request MUST approve as a new approval.

#### Scenario: A quoted approval's response is lost

- **WHEN** a VM or API-credit run that approved a quoted mandate is resumed after the approval response was lost
- **THEN** it re-sends the same approval under the same operation key and recovers the original operation's receipt, pending state or terminal outcome, with no second charge

#### Scenario: A run is resumed after the quote expired

- **WHEN** a run whose approval reached the payments service is resumed after its quote's deadline
- **THEN** it re-sends the recorded request under the same key, recovers that approval's outcome, and does not ask for, or approve with, a new quote

#### Scenario: A run is resumed after its configuration changed

- **WHEN** a run whose approval request was recorded is resumed after the buyer's `attach_agreement` policy changed
- **THEN** it re-sends the recorded request unchanged, not one built from the current configuration

#### Scenario: The run log holds the quote

- **WHEN** a buyer approves a quoted mandate
- **THEN** its run log holds the signed quote, its status, its terms hash, the operation key and the exact approval request, recorded before the approval request was first sent
