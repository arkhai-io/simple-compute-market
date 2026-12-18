## ADDED Requirements

### Requirement: Payment buyers record the verified fee quote and resume under one operation

VM, bare-metal and API-credit buyers selecting `arkhai.payments.v1` MUST append to the run log, before approving, the signed fee quote they read from the payments service, its status, its terms hash and the approval's operation key, beside the accepted Agreement bytes and `settlement_data` the run log already holds, or the finding that no quote exists for the terms. A resumed run MUST re-send the identical approval under the same operation key, derived from the transaction ID, and MUST NOT mint another key, read a newer quote for the same terms in place of the recorded one, or renegotiate.

#### Scenario: A quoted approval's response is lost

- **WHEN** a VM or API-credit run that approved a quoted mandate is resumed after the approval response was lost
- **THEN** it re-sends the same approval under the same operation key and recovers the original operation's receipt, pending state or terminal outcome, with no second charge

#### Scenario: A run is resumed after the quote expired

- **WHEN** a run whose approval reached the payments service is resumed after its quote's deadline
- **THEN** it recovers that approval's outcome under the same key and does not ask for, or approve with, a new quote

#### Scenario: The run log holds the quote

- **WHEN** a buyer approves a quoted mandate
- **THEN** its run log holds the signed quote, its status, its terms hash and the operation key, recorded before the approval request was sent
