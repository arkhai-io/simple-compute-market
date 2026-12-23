## ADDED Requirements

### Requirement: A payment approval statement is its own signed protocol

A marketplace principal MAY sign the statement a quoted payment approval carries, framed by the identity kit under a protocol tag distinct from those of marketplace requests, responses and rotations and of the payments service's receipts and quotes. Either scheme a marketplace principal may have MUST be able to sign and verify it. A verifier MUST accept the statement as nothing but a payment approval statement, and MUST NOT accept a message of another protocol as one. The statement MUST NOT authenticate a marketplace request, grant a role, or bind the principal to a payment account; a payment account it names is a resource it is about, never who signed it.

#### Scenario: A buyer of either scheme signs

- **WHEN** an Ed25519 buyer and an EIP-191 buyer each sign the statement of a quoted approval
- **THEN** each verifies under its own complete principal, with no account login or wallet configuration

#### Scenario: A statement is presented as another message

- **WHEN** a signed approval statement is presented as a marketplace request, response or rotation, or one of those is presented as an approval statement
- **THEN** it does not verify
