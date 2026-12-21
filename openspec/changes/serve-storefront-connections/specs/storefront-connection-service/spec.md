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

The first poll proven by both the storefront principal and the connection's client key, after every consented credential is issued, MUST deliver the whole set, and a poll MUST NOT deliver part of it. Only an exact repeat of that poll, with both proofs, within 600 seconds of the recorded issue instant and before an acknowledgement moves the connection, MUST recover the same sealed outcome; every other poll after delivery MUST be refused `410 redemption_closed`. No recovery, repeat or later issuance MUST restart the window or widen the set. The window MUST be counted from the earliest possible mint, no later than the first issuance attempt and no later than the consent's validity, and no mint or delayed grant MUST happen beyond it.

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

Every issuer attempt MUST be recorded under an issuer-owned identity before its call. A lost or failed reply MUST be resolved only by the identical repeat while the consent holds, and by withdrawal once it lapses, never by a timer or a list of keys. A receipt with no secret MUST NOT be delivered, and its key MUST be revoked by exact id, confirmed, before another attempt for that credential. At most one live key MUST exist per consented credential. A new attempt after the window MUST require proof of revocation or of terminal non-issuance and a valid authority, and after the consent expires MUST require a fresh approval; absence from an issuer's key list and the passing of a timer MUST NOT resolve an uncertain operation.

#### Scenario: A registry mint's reply is lost

- **WHEN** a registry issuance `PUT` gets no answer while consent holds
- **THEN** the service repeats it under the same issuance id and uses the key it answers, minting no other

#### Scenario: A repeat answers a receipt

- **WHEN** a repeated issuance answers a receipt without a secret
- **THEN** the service revokes that key by exact id and starts a new attempt only after the revocation is confirmed

#### Scenario: A set cannot complete within the window

- **WHEN** one credential is still unresolved when the window from the earliest mint ends
- **THEN** every partial grant is revoked by exact id and confirmed, no copy of a secret is kept, polls answer `503 issuance_unresolved`, and nothing is minted by retrying without a fresh approval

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

For a current `paid` connection, `payout-status` MUST answer from Arkhai payments' signed read-only readiness answer for the connection's payee, verified under the Payments signer the service pins, with a `valid_until` no later than Payments' own, and MUST refuse a stale answer. Only Payments' own signed state MUST be relayed as a state. An answer it cannot verify, a stale one, an unreachable Payments or no readiness publication MUST be answered with a signed `503 storefront_connection_unavailable`, never as a state. An `introductions` connection MUST be refused `409 payout_status_not_applicable`. The service MUST NOT record a payout answer.

#### Scenario: Payments cannot be reached

- **WHEN** a paid connection asks its payout status and Payments does not answer
- **THEN** the service answers a signed `503 storefront_connection_unavailable`, never `ready` and never a state

#### Scenario: Payments' answer is stale

- **WHEN** Payments' signed answer is past its `validUntil`
- **THEN** the service refuses it and never extends its validity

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

The set MUST be sealed under `keyset-aead` from its first mint only until the first acknowledgement that moves the connection, a disconnect, or the window's lapse, and every copy MUST be destroyed then. Outside the window the service MUST NOT keep a copy of an issued secret.

#### Scenario: The connection is acknowledged

- **WHEN** a connection is acknowledged `installed`
- **THEN** its sealed set is destroyed, and a later exact repeat of its redeem is refused `410 redemption_closed`

### Requirement: The seller-services document is signed, sequenced and expiring

The service MUST serve `arkhai.seller-services.v1` at `/.well-known/arkhai/seller-services.json` as the exact signed bytes it is configured with, carrying a required increasing `sequence`, a required `validUntil` and, for a paid connect, a `payments` entry naming the Payments and Mediation origins per environment, and MUST answer `503` with no body for a document that does not verify under its configured pins. The document MUST be signed offline by a key the service does not hold. The producer publication MUST state that a reader trusts only principals its configuration pins, never on first use, persists the highest sequence it accepted, and refuses a lower sequence, the same sequence with other content, or an expired document; and that a key rotates only by overlapping pins.

#### Scenario: A document fails its pins

- **WHEN** the configured document does not verify under the service's configured pins
- **THEN** the service answers `503` with no body

#### Scenario: An older document is replayed

- **WHEN** a reader that accepted sequence 7 is served a validly signed sequence 6
- **THEN** the producer's vectors show it refused

### Requirement: Connecting never publishes

A route of the connection service MUST NOT write a listing, approve an offer or enable paid acceptance.

#### Scenario: A connection verifies

- **WHEN** a connection is acknowledged `verified`
- **THEN** no registry listing route is called

### Requirement: The connection contract is published and held by the producer's tests

The service MUST carry a versioned `storefront-connection.v1` schema with synthetic examples and refusal vectors under its `contract_data/`, MUST declare the version it serves, and its tests MUST replay every vector against the served service and fail when a served form differs from the committed one. Each prerequisite MUST be consumed only through its producer's reviewed publication, vendored with its revision and digest.

#### Scenario: A served form drifts

- **WHEN** a route's served answer differs from the committed schema
- **THEN** the producer's contract test fails

### Requirement: Each route declares its exact-retry resolution and holds no secret for replay

The service MUST declare each route as `marketplace-identity` requires: the start, the poll and the payout status `RERUN`, and the acknowledgement, the checks and the disconnect `RECORDED`. The poll MUST answer a re-run from the connection's sealed set, a domain record, and MUST NOT record a response carrying a secret for replay. A start's exact repeat MUST be refused `409 start_repeated`. An exact retry of a `RECORDED` route past retention MUST be answered `410 exact_retry_expired`, and an acknowledgement or disconnect sent anew whose body names what the connection already is MUST be answered, signed and without a secret, with the recorded state. The connection rows and the issuers' attempt identities MUST be kept as domain records apart from the bounded replay state.

#### Scenario: A lost acknowledgement is resumed past retention

- **WHEN** a storefront repeats an acknowledgement exactly after the retention has passed
- **THEN** the service answers `410 exact_retry_expired`, and the same body sent anew is answered with the connection's recorded state and no secret

#### Scenario: A start is repeated

- **WHEN** a storefront repeats its start exactly
- **THEN** the service answers `409 start_repeated` and creates no second connection

### Requirement: Starts are bounded globally

The service MUST bound pending connections per principal and, beside that, MUST apply an operator-configured global cap on pending connections and rate of starts, refusing a start beyond either with a signed `429 starts_limited`. It MUST bound a start's registries to 1–8, its body to 16 KiB and the poll interval through `slow_down`.

#### Scenario: A caller starts with a fresh principal each time

- **WHEN** starts arrive under fresh principals beyond the global rate
- **THEN** the service refuses the excess `429 starts_limited` and calls the account service for none of them

### Requirement: Consent state ends or refuses a connection

The service MUST take `expiresIn` and `interval` from the account service's consent answer. It MUST ask the account service for the consent's state on each storefront poll and on its recovery duty's interval. It MUST deliver only while the consent holds at the first successful poll, and a consent withdrawn or lapsed after the set completed, or after verification, MUST end the connection with every key revoked by exact id and counted only on its issuer's confirmation.

#### Scenario: The consent is withdrawn after verification

- **WHEN** the account service reports a verified connection's consent withdrawn
- **THEN** the connection moves to `revoking` and then `disconnected` once every issuer confirms

#### Scenario: The set completes and the consent lapses before the first poll

- **WHEN** a set completed while the consent held and the consent lapses before the storefront's first poll
- **THEN** nothing is delivered and every minted key is revoked by exact id

### Requirement: An unconfirmed revocation leaves the connection revoking

A disconnect whose revocation an issuer has not confirmed MUST answer `revoking` and the service MUST repeat the revocation until the issuer confirms, never treating a timer or a missing key as confirmation. A request signed too long ago MUST be refused `request_stale`.

#### Scenario: An issuer does not confirm

- **WHEN** a disconnect is recorded and an issuer's revocation is unconfirmed
- **THEN** the connection answers `revoking` and a recovery duty repeats the revocation

### Requirement: The checks route is a claim that gates nothing

The service MUST keep a storefront's `arkhai.storefront-connection-checks.v1` as the storefront's claim, and no other route's answer MUST depend on it.

#### Scenario: Checks are stored

- **WHEN** a storefront puts its checks
- **THEN** they are kept as its claim and no issuance, delivery or payout answer changes
