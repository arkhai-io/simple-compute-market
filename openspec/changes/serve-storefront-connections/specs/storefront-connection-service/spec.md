## ADDED Requirements

### Requirement: Every connection request and answer is signed

The connection service MUST admit a storefront route only when the request is signed under the version 3 profile by the storefront principal its connection names, as `Market-Role: seller`, with the service's principal in its audience. Every answer, a refusal of an identified request included, MUST be signed by the service's principal under the version 3 response profile, bound to its request, carry `validUntil` and be sent `no-store`. The service MUST NOT be assigned a market role.

#### Scenario: Another principal polls a connection

- **WHEN** a request for a connection is signed by a principal other than the one its start named
- **THEN** the service answers a signed `404 connection_not_found` and changes nothing

#### Scenario: A request id is reused with another body

- **WHEN** a storefront sends a different body under a request id it used before
- **THEN** the service answers `409 request_identity_reused` and writes nothing

### Requirement: A connection issues only what the account service's consent names

A start MUST request the account service's consent to the exact connection, storefront name, base URL and principal fingerprint, case, registries, credentials and any replacement, and MUST answer the consent's user code and verification URI. The service MUST issue nothing without a consent record it verifies under the account issuer keys it pins, MUST issue only while that consent's validity holds, and MUST issue nothing the consent does not name. The consent's account MUST be the connection's approver and payee.

#### Scenario: The seller denies

- **WHEN** the account service reports the consent denied
- **THEN** the next poll answers `access_denied` and nothing is issued

#### Scenario: The consent lapses before the set is complete

- **WHEN** a consent's validity ends while one credential of its set is still unissued
- **THEN** nothing is delivered, every open attempt is withdrawn, every minted key is revoked by exact id, and the connection ends `expired` once each issuer confirms

### Requirement: A connection's set is delivered once, all or nothing

The first poll proven by both the storefront principal and the connection's client key, after every consented credential is issued, MUST deliver the whole set, and a poll MUST NOT deliver part of it. Only an exact repeat of that poll, with both proofs, within 600 seconds of the recorded issue instant and before an acknowledgement moves the connection, MUST recover the same sealed outcome; every other poll after delivery MUST be refused `410 redemption_closed`. No recovery, repeat or later issuance MUST restart the window or widen the set.

#### Scenario: The redeem reply is lost

- **WHEN** a storefront repeats its redeeming poll exactly, with both proofs, within the window
- **THEN** it receives the same sealed credentials, and nothing is issued again

#### Scenario: A new poll after delivery

- **WHEN** a storefront sends a new poll for a connection already delivered
- **THEN** the service refuses it `410 redemption_closed`

#### Scenario: One issuer is unresolved

- **WHEN** one credential's issuance is uncertain while the others are minted
- **THEN** polls answer `503 issuance_unresolved`, nothing is delivered, and no other key is minted for that credential

### Requirement: Issuance is recovered without a duplicate grant

Every issuer attempt MUST be recorded under an issuer-owned identity before its call. A lost or failed reply MUST be resolved only by the identical repeat while the consent holds, and by withdrawal once it lapses, never by a timer or a list of keys. A receipt with no secret MUST NOT be delivered, and its key MUST be revoked by exact id, confirmed, before another attempt for that credential. At most one live key MUST exist per consented credential.

#### Scenario: A registry mint's reply is lost

- **WHEN** a registry issuance `PUT` gets no answer while consent holds
- **THEN** the service repeats it under the same issuance id and uses the key it answers, minting no other

#### Scenario: A repeat answers a receipt

- **WHEN** a repeated issuance answers a receipt without a secret
- **THEN** the service revokes that key by exact id and starts a new attempt only after the revocation is confirmed

#### Scenario: The service restarts between an issuer's answer and the poll

- **WHEN** the service restarts after recording an issuer's answer and before the storefront polls
- **THEN** the next poll resumes from the recorded attempts and mints nothing again

### Requirement: Registry keys are minted only through a scoped issuer principal

The service MUST mint a dedicated write key per connection per consented registry only through the registry's issuance routes as a signed issuer principal admitted to issuance, withdrawal and exact-key revocation alone, MUST bind each issuance id to one verified registry authority stated in `Expected-Registry-Authority`, and MUST NOT hold a registry administrator secret or call the manual mint. Every surface MUST call the key dedicated, never bound. A start naming a registry the service has no issuer for MUST be refused `registry_not_issuable`.

#### Scenario: A start names a registry without an issuer

- **WHEN** a start names a registry the service is not configured to issue for
- **THEN** it is refused `400 registry_not_issuable`, naming the registry

### Requirement: Only a paid connection receives the restricted payments grant

A `paid` connection MUST receive the account service's restricted key for the consenting account, with exactly `transactions:read`, `transactions:attach`, `events:start`, `events:stop`, `events:reverse`, `balances:read`, `cases:read`, `cases:file` and `cases:append`, and an empty permission list MUST never be requested. An `introductions` connection MUST receive no payments or mediation key. The service MUST NOT hold a credential able to mint a key for another account.

#### Scenario: An introductions connection redeems

- **WHEN** an `introductions` connection is redeemed
- **THEN** it receives only its registry write keys

### Requirement: Payout status fails closed on anything but a verified ready answer

For a current `paid` connection, `payout-status` MUST answer from Arkhai payments' signed read-only readiness answer for the connection's payee, verified under the Payments signer the service pins, with a `valid_until` no later than Payments' own. An answer it cannot verify, an unreachable Payments or no readiness publication MUST be answered `error`. An `introductions` connection MUST be refused `409 payout_status_not_applicable`. Nothing MUST be recorded.

#### Scenario: Payments cannot be reached

- **WHEN** a paid connection asks its payout status and Payments does not answer
- **THEN** the service answers a signed `error` status, never `ready`

### Requirement: Installation, replacement and disconnect follow the consumed contract

An acknowledgement MUST name exactly the delivered credentials, each `installed` or `verified`, and its move MUST destroy the sealed set in the same transaction. Without an acknowledgement within 600 seconds of issue the service MUST revoke every delivered key and end the connection `install_unconfirmed`. A replacement MUST bind only to a current connection of the consenting account that no other replacement holds, and MUST retire it only on its own `verified` acknowledgement. A disconnect MUST answer `revoking` until every issuer confirms, then `disconnected`; a revocation MUST count only on its issuer's confirmation.

#### Scenario: No acknowledgement arrives

- **WHEN** 600 seconds pass after issue with no acknowledgement
- **THEN** the sealed set is destroyed, every delivered key is revoked, and the connection ends `install_unconfirmed`

#### Scenario: A replacement verifies

- **WHEN** a replacement's acknowledgement states every credential `verified`
- **THEN** the replaced connection moves to `revoking` and then `replaced` once its keys' revocations are confirmed

#### Scenario: A replacement lapses

- **WHEN** a replacement ends `install_unconfirmed`
- **THEN** its binding is released and the replaced connection keeps its keys

### Requirement: The delivered set is sealed only for the window

The delivered set MUST be sealed under `keyset-aead` only until the first acknowledgement that moves the connection, a disconnect, or the window's lapse, and destroyed then. Outside the window no copy of an issued secret MUST be kept.

#### Scenario: The connection is acknowledged

- **WHEN** a connection is acknowledged `installed`
- **THEN** its sealed set is destroyed, and a later exact repeat of its redeem is refused `410 redemption_closed`

### Requirement: The seller-services document is signed, sequenced and expiring

The service MUST serve `arkhai.seller-services.v1` at `/.well-known/arkhai/seller-services.json` as the exact signed bytes it is configured with, carrying a required increasing `sequence` and a required `validUntil`, and MUST answer `503` with no body for a document that does not verify under its configured pins. The document MUST be signed offline by a key the service does not hold. The producer publication MUST state that a reader trusts only principals its configuration pins, never on first use, persists the highest sequence it accepted, and refuses a lower sequence, the same sequence with other content, or an expired document; and that a key rotates only by overlapping pins.

#### Scenario: A document fails its pins

- **WHEN** the configured document does not verify under the service's configured pins
- **THEN** the service answers `503` with no body

#### Scenario: An older document is replayed

- **WHEN** a reader that accepted sequence 7 is served a validly signed sequence 6
- **THEN** the producer's vectors show it refused

### Requirement: Connecting never publishes

No route of the connection service MUST write a listing, approve an offer or enable paid acceptance.

#### Scenario: A connection verifies

- **WHEN** a connection is acknowledged `verified`
- **THEN** no registry listing route is called

### Requirement: The connection contract is published and held by the producer's tests

The service MUST carry a versioned `storefront-connection.v1` schema with synthetic examples and refusal vectors under its `contract_data/`, MUST declare the version it serves, and its tests MUST replay every vector against the served service and fail when a served form differs from the committed one. Each prerequisite MUST be consumed only through its producer's reviewed publication, vendored with its revision and digest.

#### Scenario: A served form drifts

- **WHEN** a route's served answer differs from the committed schema
- **THEN** the producer's contract test fails
