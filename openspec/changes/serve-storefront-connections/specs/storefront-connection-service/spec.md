## ADDED Requirements

### Requirement: Every connection request and answer is signed

The connection service MUST admit a storefront route only when the request is signed under the version 3 profile by the storefront principal its connection names, as `Market-Role: seller`, with the service's principal in its audience. Every answer, a refusal of an identified request included, MUST be signed by the service's principal under the version 3 response profile, bound to its request, carry `validUntil` and be sent `no-store`. The service MUST NOT be assigned a seller role and MUST NOT carry a role on its answers; its own requests to the account service MUST be signed as the role `connection-service`, and it MUST admit a delivery route only signed by the account service's delivery principal it pins, as the role `connection-delivery`, each role distinct from every existing role and carrying no seller authority. A request signed too long ago MUST be refused `request_stale`.

#### Scenario: A request is signed too long ago

- **WHEN** a request's signature is older than the configured freshness allows
- **THEN** the service answers a signed `request_stale` and changes nothing

#### Scenario: Another principal polls a connection

- **WHEN** a request for a connection is signed by a principal other than the one its start named
- **THEN** the service answers a signed `404 connection_not_found` and changes nothing

#### Scenario: A request id is reused with another body

- **WHEN** a storefront sends a different body under a request id it used before
- **THEN** the service answers `409 request_identity_reused` and writes nothing

### Requirement: A connection issues only what the account service's consent names

A start MUST request the account service's consent to the exact connection, storefront name, base URL, principal fingerprint and client-key digest, case, registries, credentials and any replacement, and MUST answer the consent's user code and verification URI. The service MUST issue nothing without a consent record it verifies under the dedicated connection-consent signer it pins, a key distinct from the account login issuer keys, MUST issue only while the approval's validity holds, and MUST issue nothing the consent does not name. The approval MUST bound every mint, every transfer of a secret to the service and the first successful poll alone, MUST state the origin of its validity and MUST NOT be renewed or reused; the standing record MUST be the seller's approval and provenance for an already-connected storefront and its withdrawal, and MUST NOT authorize a later mint, replacement or credential. The consent's account MUST be the connection's approver and payee.

#### Scenario: The seller denies

- **WHEN** the account service reports the consent denied
- **THEN** the next poll answers `access_denied` and nothing is issued

#### Scenario: The approval lapses before the set is complete

- **WHEN** an approval's validity ends while one credential of its set is still unissued
- **THEN** nothing is delivered, every open attempt is withdrawn, every minted key is revoked by exact id, and the connection ends `expired` once each issuer confirms

#### Scenario: A verified connection's approval has expired

- **WHEN** the approval's validity has ended and the connection is `verified`
- **THEN** the connection keeps working, nothing new is minted under it, and only a withdrawal of the standing record, a disconnect or an issuer's own expiry or revocation ends its credentials

### Requirement: A connection's set is delivered once, all or nothing

The first poll proven by both the storefront principal and the connection's client key, after every consented credential is issued, MUST deliver the whole set, and a poll MUST NOT deliver part of it. Only an exact repeat of that poll, with both proofs, within 600 seconds of the window's start and before an acknowledgement moves the connection, MUST recover the same sealed outcome; every other poll after delivery MUST be refused `410 redemption_closed`. A recovery, a repeat or a later issuance MUST NOT restart the window or widen the set. The window's start MUST be one instant, recorded before the first issuance attempt's call as the earliest possible mint, and the window MUST end 600 seconds after it whatever the approval's validity; a mint or delayed grant MUST NOT happen beyond the approval's validity or the window.

#### Scenario: The approval expires before the first acknowledgement

- **WHEN** the approval's validity ends after delivery and before the window's start plus 600 seconds, and the storefront's first acknowledgement arrives before that instant
- **THEN** the acknowledgement is accepted, and the approval's expiry gave no secret access, mint or remint and extended nothing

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

Every issuer attempt MUST be recorded under an issuer-owned identity before its call. A lost or failed reply MUST be resolved only by an authoritative receipt and exact revocation, or by withdrawal once the approval lapses, never by a timer, a name, an empty answer or a list of keys, and a lost or ambiguous delivery of the restricted payments key MUST NOT be repeated for its secret or minted again automatically. A receipt with no secret MUST NOT be delivered, and its key MUST be revoked by exact id, confirmed, before another attempt for that credential. At most one live key MUST exist per consented credential. A new attempt after the window MUST require proof of revocation or of terminal non-issuance and a valid authority, and after the approval expires MUST require a new start and a fresh approval; absence from an issuer's key list and the passing of a timer MUST NOT resolve an uncertain operation.

#### Scenario: A registry mint's reply is lost

- **WHEN** a registry issuance `PUT` gets no answer while consent holds
- **THEN** the service repeats it under the same issuance id, which resolves the outcome and answers a receipt without a secret, revokes that key by exact id and, once the revocation is confirmed, issues a new attempt under a new issuance id only while the approval holds and the window runs

#### Scenario: A repeat answers a receipt

- **WHEN** a repeated issuance answers a receipt without a secret
- **THEN** the service revokes that key by exact id and starts a new attempt only after the revocation is confirmed

#### Scenario: A set cannot complete within the window

- **WHEN** one credential is still unresolved when the window from the earliest mint ends
- **THEN** every partial grant is revoked by exact id, no copy of a secret is kept, polls answer `503 issuance_unresolved` while a revocation is unconfirmed, and nothing is minted by retrying without a new start and a fresh approval

#### Scenario: An incomplete set's revocations are confirmed

- **WHEN** every partial grant's revocation is confirmed by its issuer
- **THEN** the connection ends `expired` and polls answer `expired_token`

#### Scenario: The service restarts between an issuer's answer and the poll

- **WHEN** the service restarts after recording an issuer's answer and before the storefront polls
- **THEN** the next poll resumes from the recorded attempts and mints nothing again

### Requirement: Registry keys are minted only through a scoped issuer principal

The service MUST mint a dedicated write key per connection per consented registry only through the registry's issuance routes as a signed issuer principal admitted to issuance, withdrawal and exact-key revocation alone, MUST bind each issuance id to one verified registry authority stated in `Expected-Registry-Authority`, and MUST NOT hold a registry administrator secret or call the manual mint. Every surface MUST call the key dedicated, never bound. A start naming a registry the service has no issuer for MUST be refused `registry_not_issuable`.

#### Scenario: A start names a registry without an issuer

- **WHEN** a start names a registry the service is not configured to issue for
- **THEN** it is refused `400 registry_not_issuable`, naming the registry

### Requirement: Only a paid connection receives the restricted payments grant, delivered in a request

A `paid` connection MUST receive the account service's restricted key for the consenting account, with exactly `transactions:read`, `transactions:attach`, `events:start`, `events:stop`, `events:reverse`, `balances:read`, `cases:read`, `cases:file` and `cases:append`, and an empty permission list MUST never be requested. An `introductions` connection MUST receive no payments or mediation key. The service MUST NOT hold a credential able to mint a key for another account. The service MUST record an attempt id, the window's start and the grant's binding — the connection, the approval, the payee, the permission digest, the storefront's principal fingerprint and the client-key digest — before it asks the account service to mint, and MUST receive the key only in a delivery request signed by the account service's delivery principal to its fixed endpoint, never in an answer and never at a caller-supplied address.

#### Scenario: The key is delivered

- **WHEN** the account service delivers the key for an `awaiting` attempt within the window and every binding equals the service's record
- **THEN** the service seals the secret and moves the attempt to `sealed` in one transaction, and answers a receipt without a secret

#### Scenario: A delivery is repeated exactly

- **WHEN** the same delivery is repeated under the same attempt id
- **THEN** the service answers the same receipt, seals nothing again, and no second key exists

#### Scenario: A delivery is late

- **WHEN** a delivery arrives after the window ended or after the attempt is `fenced` or `withdrawn`
- **THEN** the service refuses it `409 delivery_fenced`, keeps no copy of its secret, and revokes the key by exact id

#### Scenario: A delivery's binding differs

- **WHEN** a delivery names a connection, approval, key id, permission digest, payee, fingerprint or client-key digest that is not the recorded one
- **THEN** the service refuses it `409 delivery_mismatch`, seals nothing, and revokes the key by exact id

#### Scenario: The delivery's acknowledgement is lost

- **WHEN** the service sealed a delivery and its receipt did not reach the account service
- **THEN** the account service's authoritative key state and the service's custody state agree on the key's id, nothing is minted again, and nothing is revoked

#### Scenario: The delivery is lost

- **WHEN** the account service reports a key minted for an attempt whose delivery the service never sealed
- **THEN** the key is revoked by exact id, confirmed by the account service, and the connection ends until a new start is approved

#### Scenario: The sealed copy is destroyed

- **WHEN** the first acknowledgement destroys the sealed copy of a delivered key
- **THEN** the attempt is `acknowledged`, the key stays live, and no deletion of a receipt or status record revokes it

#### Scenario: The sealed copy is destroyed on a failure

- **WHEN** a lapse, an expiry or a disconnect destroys the sealed copy
- **THEN** the attempt is `withdrawn` and the key is revoked by exact id, counted only on the account service's confirmation

#### Scenario: An introductions connection redeems

- **WHEN** an `introductions` connection is redeemed
- **THEN** it receives only its registry write keys

### Requirement: The custody state, the mint request and the delivery principal are decided and read

The service MUST answer an attempt's custody state, `awaiting`, `sealed`, `fenced`, `acknowledged` or `withdrawn`, to the delivery principal it pins alone, as a `RERUN` read without a secret. It MUST admit a delivery only from that pinned delivery principal as the role `connection-delivery`, a key distinct from the consent signer and from the login issuer keys, and MUST refuse a delivery signed by another signer or under another role. It MUST repeat a lost mint request under the same attempt id and take the attempt's state as the answer, mint nothing new after an uncertain outcome, and take the key's id for comparison from the account service's key-state read where the mint answer was lost. It MUST relay only a verification URI equal to the `/connect` page the signed seller-services document names, and MUST refuse a consent answer naming another with a signed `503 storefront_connection_unavailable`, issuing nothing.

#### Scenario: The custody state is read

- **WHEN** the delivery principal reads an attempt's custody state
- **THEN** the service answers one of the five states, signed and without a secret, and answers no other caller

#### Scenario: A lost mint request is repeated

- **WHEN** a mint request is lost and repeated under the same attempt id
- **THEN** the attempt's state answers it, and no second mint is requested

#### Scenario: A delivery comes from another signer or role

- **WHEN** a delivery is signed by a key other than the pinned delivery principal, or under another role
- **THEN** the service refuses it, seals nothing and keeps no copy of its secret

#### Scenario: A consent answer names another verification page

- **WHEN** the account service's consent answer names a verification URI other than the document's `/connect`
- **THEN** the service answers a signed `503 storefront_connection_unavailable` and issues nothing

#### Scenario: A mint answer was lost

- **WHEN** the mint answer was lost and a delivery arrives naming the key's id
- **THEN** the service compares it with the id the account service's key-state read states for the attempt

#### Scenario: A first delivery attempt crashed

- **WHEN** an exact repeat of a delivery is answered `exact_retry_outcome_unknown` and the custody state is `awaiting` within the window
- **THEN** the same payload is accepted under a new request id and the same attempt, and sealed once, and when the custody state is `sealed` no second copy is sealed

### Requirement: Payout status fails closed on anything but a verified ready answer

For a current `paid` connection, `payout-status` MUST answer from Arkhai payments' signed read-only readiness answer for the connection's payee, verified under the Payments signer the service pins, with a `valid_until` no later than Payments' own, and MUST refuse a stale answer. Only Payments' own signed state MUST be relayed as a state. An answer it cannot verify, a stale one, an unreachable Payments or no readiness publication MUST be answered with a signed `503 storefront_connection_unavailable`, never as a state. An `introductions` connection MUST be refused `409 payout_status_not_applicable`. The service MUST NOT record a payout answer.

#### Scenario: Payments cannot be reached

- **WHEN** a paid connection asks its payout status and Payments does not answer
- **THEN** the service answers a signed `503 storefront_connection_unavailable`, never `ready` and never a state

#### Scenario: Payments' answer is stale

- **WHEN** Payments' signed answer is past its `validUntil`
- **THEN** the service refuses it and never extends its validity

### Requirement: Installation, replacement and disconnect follow the consumed contract

An acknowledgement MUST name exactly the delivered credentials, each `installed` or `verified`, and its first move MUST destroy the sealed set in the same transaction. Without a first acknowledgement before 600 seconds after the window's start the service MUST revoke every delivered key and end the connection `install_unconfirmed`; that deadline MUST govern the first acknowledgement alone, a later acknowledgement moving `installed` to `verified` MUST need no secret and MUST have no deadline here, and the service MUST verify the acknowledgement's two bound proofs, the storefront principal's signature and the connection's client key's, and record the storefront's attestation as its claim, never as the service's own observation of a running storefront, and an acknowledgement naming what the connection already is MUST move nothing. A replacement MUST need its own fresh, explicit approval, MUST bind only to a current connection of the consenting account that no other replacement holds, and MUST retire it only on its own `verified` acknowledgement, its running verification apart from `installed`; the prior connection MUST stay active until then. A replacement's binding MUST be released only on authoritative terminal evidence that it will not be `verified`: denied, expired, `install_unconfirmed`, disconnected, withdrawn or replaced, each once its own revocations are confirmed; while it is `installed`, `revoking` or `issuance_uncertain` the binding MUST stand, and a failed replacement MUST NOT revoke the prior connection. A disconnect MUST answer `revoking` until every issuer confirms, then `disconnected`; a revocation MUST count only on its issuer's confirmation.

#### Scenario: No acknowledgement arrives

- **WHEN** 600 seconds pass after the window's start with no acknowledgement
- **THEN** the sealed set is destroyed, every delivered key is revoked, and the connection ends `install_unconfirmed`

#### Scenario: An installed connection is later verified

- **WHEN** a connection acknowledged `installed` is later acknowledged `verified` by the storefront
- **THEN** it moves to `verified`, no sealed copy is involved, and no deadline of the window applies

#### Scenario: A replacement verifies

- **WHEN** a replacement's acknowledgement states every credential `verified`
- **THEN** the replaced connection moves to `revoking` and then `replaced` once its keys' revocations are confirmed

#### Scenario: A replacement lapses

- **WHEN** a replacement ends `install_unconfirmed`
- **THEN** its binding is released and the replaced connection keeps its keys

#### Scenario: An installed replacement holds its predecessor

- **WHEN** a replacement is `installed` and not yet `verified`, and another replacement of the same connection is started
- **THEN** the second is refused while the first holds the binding, and the predecessor keeps its keys

#### Scenario: An installed replacement is disconnected

- **WHEN** the seller disconnects an `installed` replacement and its revocations are confirmed
- **THEN** its binding on the predecessor is released, the predecessor is not revoked, and a new replacement may bind it

#### Scenario: A replacement's end is unresolved

- **WHEN** a replacement is `revoking` or `issuance_uncertain`
- **THEN** its binding stands until authoritative terminal evidence, and the predecessor is neither released for another replacement nor revoked

#### Scenario: A later verified acknowledgement is attested

- **WHEN** a connection acknowledged `installed` is acknowledged `verified` with both bound proofs
- **THEN** the service records the storefront's attestation and moves the connection, and never states that it observed the storefront running

### Requirement: The delivered set is sealed only for the window

The set MUST be sealed under `keyset-aead` from its first mint, or the sealing of a delivered secret, only until the first acknowledgement that moves the connection, a disconnect, or the window's lapse, and every copy MUST be destroyed then, recording a destruction on that acknowledgement as `acknowledged` and any other as `withdrawn`. Outside the window the service MUST NOT keep a copy of an issued secret.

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

The service MUST carry a versioned `storefront-connection.v1` schema, covering its storefront routes and its delivery routes, with synthetic examples and refusal vectors under its `contract_data/`, MUST declare the version it serves, and its tests MUST replay every vector against the served service and fail when a served form differs from the committed one. Each prerequisite MUST be consumed only through its producer's reviewed publication, vendored with its revision and digest.

#### Scenario: A served form drifts

- **WHEN** a route's served answer differs from the committed schema
- **THEN** the producer's contract test fails

### Requirement: Each route declares its exact-retry resolution and holds no secret for replay

The service MUST declare each route as `marketplace-identity` requires: the start, the poll and the payout status `RERUN`, and the acknowledgement, the checks, the disconnect and the account service's delivery `RECORDED`, and the delivery's status read `RERUN`; a delivery's secret MUST NOT be recorded for replay and its replay state MUST hold the request's hash alone. The poll MUST answer a re-run from the connection's sealed set, a domain record, and MUST NOT record a response carrying a secret for replay. A start's exact repeat by the same principal under the same request id and body, while that connection is pending, MUST be answered with the same connection and a fresh device code that invalidates the earlier one, the user code and verification URI unchanged, without restarting or extending any deadline, restoring any permission, recording the device code for replay or touching an approval, a grant issued or a `verified` connection; once the start is no longer pending, the repeat MUST be answered as applied, without a device code. An exact retry of a `RECORDED` route past retention MUST be answered `410 exact_retry_expired`, and an acknowledgement or disconnect sent anew whose body names what the connection already is MUST be answered, signed and without a secret, with the recorded state. A client that receives a recorded answer past its `validUntil` MUST be able to read the current state the same way. The connection rows and the issuers' attempt identities MUST be kept as domain records apart from the bounded replay state.

#### Scenario: A lost acknowledgement is resumed past retention

- **WHEN** a storefront repeats an acknowledgement exactly after the retention has passed
- **THEN** the service answers `410 exact_retry_expired`, and the same body sent anew is answered with the connection's recorded state and no secret

#### Scenario: A pending start is repeated

- **WHEN** a storefront repeats its start exactly while the connection is pending
- **THEN** the service answers the same connection with a fresh device code, the earlier code is invalid, the user code, verification URI, `expiresIn` and approval validity are the first start's, and no second connection exists

#### Scenario: A start is repeated after approval

- **WHEN** a storefront repeats its start exactly after the approval, or after any grant was issued
- **THEN** the service answers the connection as applied, with no device code, and changes nothing

#### Scenario: A recorded acknowledgement answer arrives past its validity

- **WHEN** a recorded answer to a repeated acknowledgement arrives after its `validUntil`
- **THEN** a client reads the connection's current state by sending the same body anew, and the answer is signed, without a secret, with a fresh `validUntil`

### Requirement: Starts are bounded globally

The service MUST bound pending connections per principal and, beside that, MUST apply an operator-configured global cap on pending connections and rate of starts, refusing a start beyond either with a signed `429 starts_limited`. It MUST bound a start's registries to 1–8, its body to 16 KiB and the poll interval through `slow_down`.

#### Scenario: A caller starts with a fresh principal each time

- **WHEN** starts arrive under fresh principals beyond the global rate
- **THEN** the service refuses the excess `429 starts_limited` and calls the account service for none of them

### Requirement: Consent state ends or refuses a connection

The service MUST take `expiresIn` and `interval` from the account service's consent answer. It MUST ask the account service for the consent's state, one signed read carrying the approval's state and the standing record's, on each storefront poll and on its recovery duty's interval. It MUST deliver only while the approval holds at the first successful poll. A standing record withdrawn after the set completed, or after verification, MUST end the connection with every key revoked by exact id and counted only on its issuer's confirmation, and an approval that expired after delivery MUST end nothing. An account service that does not answer MUST be taken to have said nothing: the last verified state MUST stand, delivery and issuance MUST wait for a fresh verified state, and silence MUST NOT revoke or grant anything.

#### Scenario: The account service does not answer

- **WHEN** the consent-state read gets no answer for a verified connection
- **THEN** the connection stays as it was, nothing is revoked or issued, and delivery waits for a verified answer

#### Scenario: The standing record is withdrawn after verification

- **WHEN** the account service reports a verified connection's standing record withdrawn
- **THEN** the connection moves to `revoking` and then `disconnected` once every issuer confirms

#### Scenario: The set completes and the approval lapses before the first poll

- **WHEN** a set completed while the approval held and the approval lapses before the storefront's first poll
- **THEN** nothing is delivered and every minted key is revoked by exact id

### Requirement: An unconfirmed revocation leaves the connection revoking

A disconnect whose revocation an issuer has not confirmed MUST answer `revoking` and the service MUST repeat the revocation until the issuer confirms, never treating a timer or a missing key as confirmation.

#### Scenario: An issuer does not confirm

- **WHEN** a disconnect is recorded and an issuer's revocation is unconfirmed
- **THEN** the connection answers `revoking` and a recovery duty repeats the revocation

### Requirement: The checks route is a claim that gates nothing

The service MUST keep a storefront's `arkhai.storefront-connection-checks.v1` as the storefront's claim, and every other route's answer MUST NOT depend on it.

#### Scenario: Checks are stored

- **WHEN** a storefront puts its checks
- **THEN** they are kept as its claim and no issuance, delivery or payout answer changes
