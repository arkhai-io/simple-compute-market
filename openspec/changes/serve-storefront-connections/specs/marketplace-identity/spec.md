## ADDED Requirements

### Requirement: The account service's storefront-connection consent request binds whole identities

The account service MUST accept a storefront connection's consent request only over an authenticated, encrypted channel, signed under the version 3 profile by the one connection-service principal it pins, as the role `connection-service`, to an audience dedicated to it; the role MUST be distinct from every existing role and carry no seller authority, and the caller MUST NOT be the BFF caller, a buyer certificate or an account key. The request MUST carry one typed detail, `arkhai.storefront-connection.v1`, naming the connection, the storefront's name, base URL, complete principal and full client-key digest, the case, the registries, the credentials with their permissions, the permissions the account service retains and never delivers, and any replacement. The detail MUST have one spelling: registries in ascending order without duplicates, one `registry-write` credential per registry in that order, then `payments` in a paid request, and the permissions in their published order; another spelling, an undefined member, or a retained permission that is also among the delivered ones MUST be refused `422 malformed_request`. Its digest MUST be the unpadded base64url SHA-256 of its RFC 8785 canonical JSON, the retained permissions included. SCM publishes this wire as synthetic, reviewed producer vectors through the identity kit, and a service consuming it MUST adopt it only through the account service's reviewed publication of an implementation that replays them. The wire MUST NOT widen the buyer certificate, the account key or a buyer login or BFF grant, and MUST put no account certificate on the storefront.

#### Scenario: A detail is spelled another way

- **WHEN** a consent request names its registries out of order, repeats one, or carries an undefined member
- **THEN** the account service refuses it `422 malformed_request`

#### Scenario: A delivered permission is named as retained

- **WHEN** a paid detail names as retained a permission its payments credential also delivers
- **THEN** the account service refuses it `422 malformed_request`

#### Scenario: A retained permission is changed

- **WHEN** two details differ only in the retained permission
- **THEN** their digests differ

#### Scenario: A detail names a fingerprint in place of an identity

- **WHEN** a consent request carries a fingerprint and not the complete principal or the full client-key digest
- **THEN** the account service refuses it `422 malformed_request`

### Requirement: The account service serves seven named operations with defined retries and refusals

The account service MUST serve, each as a `POST` under its private `/connections/` prefix, signed by the pinned connection service as the role `connection-service` and bound to the resource it names, and each answered signed by the consent signer: `consent_request` at `consents`, `consent_state` at `{connection}/state`, `grant` at `{connection}/grant`, `grant_state` at `{connection}/grant/{attempt}`, `acknowledge` at `{connection}/acknowledge`, `withdraw` at `{connection}/withdraw` and `payout_readiness` at `{connection}/payout-readiness`. `withdraw` MUST be `RECORDED` and every other operation `RERUN`, a repeat recognised from the domain record. Each body MUST have one form, the one the identity kit's published producer vectors fix, and an undefined member MUST be refused `422 malformed_request`. A connection, attempt, approval and standing record MUST each be named by 1 to 128 ASCII characters, the first a letter or digit and the rest letters, digits, `_`, `.`, `:` or `-`. A refusal's whole body MUST be its `code`, the profile's own refusals keeping the profile's form. The refusals MUST be: `422 malformed_request` for a detail, permission list, retained value or withdrawal cause outside what is admitted; `409 consent_mismatch`; `409 paid_connections_not_offered`; `503 storefront_connections_off`, non-final and recording nothing, for a consent request or a first grant while switched off for storefront connections; `503 paid_connections_unavailable`, non-final and recording nothing, for a consent request or a first grant while a dependency paid connections need is failing; `429 consent_requests_limited` for pending requests at their cap; `503 consent_code_unavailable` for a pending code that can no longer be opened, until the request expires; `400 slow_down` for a pending consent read too soon, distinct from that cap; `409 grant_in_progress`, `503 issuance_unresolved` and `409 grant_exists` for another attempt on the connection; `503 issuance_unresolved` also while the account's paid issuance is held or a paid grant's prerequisite is of unknown outcome, the answer not saying which; `502 grant_refused` for a definitive refusal by the key provider, of the paid key or of its prerequisite; `410 consent_lapsed` for a first grant at or after the approval's end; `410 grant_window_lapsed` for a first grant at or after the window's end while the approval holds; `410 connection_withdrawn` for a grant after the standing record has begun to end; `409 grant_closed` for a grant under a closed attempt or a connection closed to grants; `409 consent_not_approved`, also for a grant before the approval instant on the account service's clock; `410 consent_request_lapsed`; `404 connection_not_found` for a connection the account service holds nothing for; the non-final `503 attempt_pending`; `503 delivery_unresolved`, non-final, for a report for an active paid connection whose delivery no verified `sealed` or `acknowledged` status proves; `409 grant_missing`, final, for a report for a paid connection definitely issued no key; and `503 payout_readiness_unavailable`. A refusal not given for an operation MUST be taken to prove nothing. These requirements state what the account service owes; an implementation is relied on only through its reviewed publication.

#### Scenario: A report precedes proof of delivery

- **WHEN** a report arrives for a paid connection whose key is minted and whose delivery is not proven
- **THEN** the account service answers `503 delivery_unresolved`, records nothing, and judges a repeat afresh

#### Scenario: A report names a paid connection with no key

- **WHEN** a report arrives for a paid connection for which no key was minted
- **THEN** the account service answers `409 grant_missing`, records no acknowledgement and admits no later grant for the connection

#### Scenario: A mint's outcome is unknown

- **WHEN** a report arrives for an active paid connection whose mint outcome is unknown
- **THEN** the account service answers `503 delivery_unresolved`, never `grant_missing`

#### Scenario: The key provider refuses

- **WHEN** the key provider definitively issues nothing for an attempt
- **THEN** the account service answers `502 grant_refused`, and states the attempt's key `not_minted`

### Requirement: The account service commits a consent request only within its bound

The account service MUST create a consent only while the committing transaction's instant is no later than the request's `Market-Request-Origin` plus 600 seconds, and otherwise MUST refuse `410 consent_request_lapsed` and record nothing, an exact retry and a request already admitted included. It MUST keep the state of a consent it accepted readable and MUST NOT answer `connection_not_found` for it.

#### Scenario: An admitted request commits late

- **WHEN** a consent request admitted in time would commit more than 600 seconds after its origin
- **THEN** the account service creates nothing and refuses it `410 consent_request_lapsed`

### Requirement: A pending consent answers its first user code again and issues no device code

The account service MUST answer a consent request `{user_code, verification_uri, expires_at, interval}` and MUST issue no device code. An exact repeat by the same authenticated caller while the consent is pending MUST answer the first user code, verification URI and expiry, and MUST extend no deadline; once the consent is no longer pending, a repeat MUST answer its state with no code; a request for the same connection with another body MUST be refused `409 consent_mismatch`. The account service MUST bound the code's life, the attempts to enter it and the consent requests it accepts from a caller. It MUST keep the pending code only under its established storage protection, never as durable plaintext, and MUST NOT write it to a log, an audit record or a replay record. A user code alone MUST grant nothing: approval MUST need the seller's sign-in on the `/connect` page behind the existing login, the typed fingerprint match and an explicit decision.

#### Scenario: A pending consent is repeated

- **WHEN** the connection service repeats a pending consent request exactly
- **THEN** the account service answers the same user code, verification URI and expiry, and no device code

#### Scenario: Another caller or another body asks for the code

- **WHEN** a request for a pending consent is signed by another principal, or names the same connection with another body
- **THEN** the account service refuses it and answers no user code

#### Scenario: A decided consent is repeated

- **WHEN** a consent request is repeated after its approval, denial or expiry
- **THEN** the account service answers its state and no user code

### Requirement: The consent record and the transfers are signed by separate, purpose-bound keys

The account service MUST sign the consent record, and its answers to the connection service, with a dedicated consent signer, and MUST sign a delivery, a fence and a custody-status read with a dedicated transfer signer. The two MUST be distinct from each other, from the login issuer keys and from its custody signer, and neither MUST sign what the other does. The consent record MUST be a compact JWS of type `arkhai-storefront-consent+jws` naming its format, the connection service as audience, the consenting account, the approval, the standing record, the request's details whole, the approval instant and its exclusive end, 600 seconds later. A record whose details differ from the request's in any member MUST be refused. A consent for a replacement MUST be approved only by the account that owns the replaced connection.

#### Scenario: A consent names more than the request

- **WHEN** a consent record's details name a credential, registry or permission the request did not
- **THEN** the record is refused and nothing is issued under it

#### Scenario: A replacement is approved by another account

- **WHEN** a consent for a replacement is approved by an account other than the one that owns the replaced connection
- **THEN** the account service refuses the replacement

#### Scenario: A record is signed by another of the account service's keys

- **WHEN** a consent record is signed by a login issuer key or by the transfer signer
- **THEN** the record is refused

#### Scenario: A delivery is signed by the consent signer

- **WHEN** a delivery, a fence or a custody-status read is signed by the consent signer
- **THEN** it is refused

### Requirement: The account service answers one signed consent-state read

The account service MUST answer one signed consent-state read, for the consent's whole life, carrying the approval's state (`pending`, `approved`, `denied`, `expired`) with its bounds, the standing record's state (`active`, `revoking`, `ended`) and the consent record, with the instant read and the answer's validity. `approved` MUST be answered only while the approval holds; from its end the read MUST answer `expired` with that end, the consent record and the standing record kept, and the approval's end alone MUST NOT change the standing record, the lapse of a never-used paid approval apart. A standing record that is not `active` MUST carry its cause: `withdrawn`, `disconnected`, `replaced`, `lapsed` or `failed`; an `active` one MUST leave the member out, never `null`. A record that has begun to end MUST read `revoking` while any revocation the account service owes is unconfirmed, and `ended` MUST mean every one is confirmed. The account service MUST judge the approval's start, inclusive, and its end, exclusive, on its own clock. The approval MUST bound every mint, every transfer of a secret and the first successful poll, and MUST NOT be renewed or reused; the standing record MUST authorize no later issuance. No other read or signal MUST carry a consent's state.

#### Scenario: A withdrawal is read

- **WHEN** the seller withdraws the standing record
- **THEN** the account service's read answers `revoking` and then `ended`, each with the cause `withdrawn`, and no other signal carries it

#### Scenario: A given approval has ended

- **WHEN** the state is read at or after the `valid_until` of an approval under which a paid key was minted, its standing record `active`
- **THEN** the account service answers the approval `expired` with that `valid_until`, the consent record and the standing record `active`, and mints nothing

#### Scenario: A pending consent is read too often

- **WHEN** a pending consent is read again sooner than its interval
- **THEN** the account service answers `400 slow_down`, and not `consent_requests_limited`

### Requirement: The connection service ends a connection by one withdrawal with its cause

The account service MUST accept from the connection service a withdrawal naming the connection, the standing record, the details digest and a cause, `disconnected`, `lapsed` or `failed`, and MUST revoke by exact id every key it holds for that connection. The withdrawal MUST end that connection alone. A cause only the seller or a replacement gives, `withdrawn` or `replaced`, MUST be refused from the connection service. A withdrawal that finds the standing record already ending MUST be answered with that record as it stands, its recorded cause unchanged.

#### Scenario: A failed connection is ended

- **WHEN** the connection service withdraws a connection with the cause `failed`
- **THEN** the account service moves its standing record to `revoking` and then `ended` with that cause, and changes no other connection

#### Scenario: The connection service states the seller's cause

- **WHEN** the connection service sends a withdrawal with the cause `withdrawn`
- **THEN** the account service refuses it and changes nothing

### Requirement: A standing record keeps the first cause recorded for its end

The account service MUST order every end of a standing record in one sequence — the seller's withdrawal, the connection service's, a replacement's retirement, a custody status, and the lapse of a never-used paid approval at its own instant — and MUST record the first one's cause. A later end MUST NOT change the cause, return the record to an earlier state or cancel a revocation; it MUST add any revocation not yet owed, each by exact id and once. On a verified custody status for an attempt's whole binding stating `fenced` or `withdrawn`, for a connection with no recorded acknowledgement, the account service MUST, in one transaction, owe the revocation of the exact key and begin the standing record's end if it has not begun, with the cause `failed`. It MUST NOT infer `withdrawn`, `disconnected` or `lapsed` from a custody status, from silence or from its own clock, the never-used approval's lapse apart. A terminal status that contradicts another already verified for the attempt, or a recorded acknowledgement, MUST be taken as evidence of nothing: it MUST revoke nothing, end nothing and clear no hold.

#### Scenario: A fenced status is read before any withdrawal

- **WHEN** a verified status states a marked attempt `fenced` and no end of its standing record is recorded
- **THEN** the standing record reads `revoking` with the cause `failed`, the exact key is revoked, and the record reads `ended` only once every revocation owed is confirmed

#### Scenario: The withdrawal follows the status

- **WHEN** the connection service's withdrawal with the cause `disconnected` arrives after a `withdrawn` status began the end
- **THEN** the account service answers the standing record with the cause `failed`, and revokes no key a second time

#### Scenario: The withdrawal came first

- **WHEN** a withdrawal with the cause `lapsed` or `disconnected` is recorded and a `withdrawn` status is verified afterwards
- **THEN** the standing record keeps the withdrawal's cause, and the exact key is revoked once

#### Scenario: A status contradicts a recorded acknowledgement

- **WHEN** an acknowledgement is recorded for a connection and a status for its attempt states `withdrawn`
- **THEN** the account service revokes nothing, ends nothing and clears no hold on it

### Requirement: The account service mints a restricted paid grant once per attempt, bound to the exact grant

The account service MUST record the connection service's attempt id before it calls its key provider, MUST mint at most once per attempt, and MUST mint only after the connection service's request and only while both the approval and the window hold, judging the window on its own clock as the earlier of the stated start and the request's arrival, plus 600 seconds, exclusive. The binding — the attempt, connection, approval, payee, permission digest, the storefront's complete principal, the client-key digest and the window's start and end — MUST equal the account service's own record of the grant or the request MUST be refused. It MUST answer without a secret, with the key's id once minted. A repeat under the same attempt MUST answer the attempt's record and mint nothing. While the outcome of its call for the paid key is unknown it MUST answer the non-final `503 attempt_pending`, never a refusal or `not_minted`. Another attempt for the connection MUST be refused while an attempt is not proven to have issued nothing. From the attempt's recording until it is closed or the outcome of the call for the paid key is known, the prerequisite's issuance in flight included, a repeat and a key-state read MUST answer `503 attempt_pending`. A recorded attempt MUST answer its record; a recorded attempt named under another binding MUST be refused `409 consent_mismatch` and unchanged. A first grant under an unrecorded attempt MUST be judged as "The account service judges a first grant in one order" gives. The account service MUST NOT make a call that could create a key once the standing record has begun to end, at or after either bound, or with the paid gate shut, and MUST revoke by exact id a key that a call yields after a withdrawal. It MUST durably mark a call, for the paid key and for its prerequisite, before making it, in a transaction that excludes the attempt's closure, and MUST NOT make a marked call again; an unknown outcome MUST be settled only by reads that create nothing and by revocation. A recorded attempt whose paid call is unmarked MUST be closed no later than the first of the approval's end, the window's end and the standing record's end, or on recovery where the service was not running then. A recovery MUST close it where a prerequisite has failed or is unknown, and otherwise MUST either close it or, only while every gate holds, make the one marked call. A closed attempt MUST answer the prerequisite's answer where that failed or is unknown, else the refusal that holds, else `409 grant_closed`, and its key state MUST be `not_minted`. Closing an attempt MUST NOT clear any other hold.

#### Scenario: The service recovers an unmarked attempt after a bound

- **WHEN** the account service recovers a recorded attempt with no call mark after its window's end
- **THEN** it closes the attempt, states the key `not_minted` and makes no call for the paid key

#### Scenario: The service recovers a marked attempt

- **WHEN** the account service recovers an attempt whose paid call is marked and has no outcome
- **THEN** it makes no second call, answers `503 attempt_pending` and keeps the hold

#### Scenario: A closure and a call race

- **WHEN** one worker closes an unmarked attempt while another is about to mark its call
- **THEN** only one succeeds, and a closed attempt is never called for

#### Scenario: A lost mint request is repeated

- **WHEN** the connection service repeats a mint request under the same attempt id
- **THEN** the account service answers the attempt's record, mints no second key and answers no secret

#### Scenario: A mint is requested outside a bound

- **WHEN** a mint is requested at or after the approval's end or the window's end
- **THEN** the account service mints nothing, closes the attempt, and refuses it `410 consent_lapsed` or, while the approval holds, `410 grant_window_lapsed`

#### Scenario: A refused first mint is repeated

- **WHEN** a mint refused for a bound or a withdrawal is repeated
- **THEN** the account service answers the same refusal and calls its key provider for nothing

#### Scenario: Another attempt follows an uncertain one

- **WHEN** a mint is requested under a new attempt id while an earlier attempt's outcome is unknown
- **THEN** the account service refuses it `503 issuance_unresolved` and mints nothing

### Requirement: The account service judges a first grant in one order

The paid gate is the authoritative decision of the account service's configuration and operator state whether paid connections are offered; missing required configuration MUST shut it, and so MUST switching the service off for storefront connections. A passing failure of a dependency MUST NOT be taken as a shut gate. After admission and the recognition of a recorded attempt, a switched-off account service MUST refuse a first grant `503 storefront_connections_off` and record nothing. Otherwise the account service MUST judge a first grant in one transaction, answering the first case that holds: the consent's own checks, `connection_not_found`, `consent_mismatch` and `consent_not_approved`; a standing record that has begun to end other than by the lapse of an eligible never-used paid approval, `410 connection_withdrawn`; the approval's end, `410 consent_lapsed`; the window's end, `410 grant_window_lapsed`; a connection closed to grants, `409 grant_closed`; another attempt on the connection, `409 grant_in_progress` while outstanding, `503 issuance_unresolved` while its outcome is unknown and `409 grant_exists` once a key was issued; the account's paid issuance held, `503 issuance_unresolved`; and the paid gate shut, `409 paid_connections_not_offered`. `connection_withdrawn`, `consent_lapsed`, `grant_window_lapsed` and `paid_connections_not_offered` MUST record the attempt closed with nothing minted in the refusing transaction, and a repeat MUST answer the same refusal whatever has changed since. Every other refusal of this order MUST record nothing, a repeat being judged afresh. Where none of these holds and a dependency paid connections need is failing, the account service MUST answer the non-final `503 paid_connections_unavailable`, record nothing and make no call, and MUST answer a consent request the same. Once an attempt is recorded and before its call is marked, it MUST make no call while the dependency fails, answering `503 attempt_pending`, and either make the one call when the dependency returns and every gate holds or close the attempt at its bound. The account service MUST judge the standing record, both bounds and the paid gate again immediately before its one call for the paid key, and a case that holds then MUST close the attempt with its refusal and make no call.

#### Scenario: A grant arrives while switched off

- **WHEN** a first grant arrives while the account service is switched off for storefront connections, and the same attempt is repeated once it is on with nothing else refusing
- **THEN** the account service answers `503 storefront_connections_off` and records nothing, and then judges the repeat afresh

#### Scenario: Several refusals hold at once

- **WHEN** a first grant arrives while the connection has another attempt outstanding, the account's paid issuance is held and the paid gate is shut
- **THEN** the account service answers `409 grant_in_progress`, records nothing for the new attempt and mints nothing

#### Scenario: The approval has ended and the gate is shut

- **WHEN** a first grant arrives after the approval's end while the paid gate is shut
- **THEN** the account service answers `410 consent_lapsed` and closes the attempt

#### Scenario: The paid gate is shut and later opened

- **WHEN** a first grant is refused `409 paid_connections_not_offered` and the same attempt is repeated once the gate is open
- **THEN** the account service answers the same refusal, states the key `not_minted` and calls its key provider for nothing

#### Scenario: The account is held through another connection

- **WHEN** a first grant arrives while an issuance for another connection of the account is unresolved
- **THEN** the account service answers `503 issuance_unresolved` and records nothing, and judges a repeat under the same attempt afresh

#### Scenario: A passing outage records nothing

- **WHEN** a first grant that nothing in the order refuses arrives while a dependency is failing, and the same attempt is repeated once it returns
- **THEN** the account service answers `503 paid_connections_unavailable`, records nothing and calls nothing, and then judges the repeat afresh

#### Scenario: An outage follows the refusal's read

- **WHEN** the key state of an attempt refused `503 paid_connections_unavailable` is read and the attempt is then repeated
- **THEN** the read answers `not_minted` and the repeat `409 grant_closed`

#### Scenario: A dependency fails before the call

- **WHEN** a dependency fails after an attempt is recorded and before its paid call is marked
- **THEN** the account service makes no call while it fails and answers `503 attempt_pending`

#### Scenario: The gate shuts before the call

- **WHEN** the paid gate shuts after a first grant was admitted and before the call for the paid key
- **THEN** the account service makes no call, closes the attempt and answers `409 paid_connections_not_offered`

### Requirement: A never-used paid approval lapses at its instant

A paid approval is eligible where no paid key was ever minted under it and, at its `valid_until`, no issuance under it, paid or prerequisite, is outstanding or of unknown outcome. The account service MUST treat an eligible approval's standing record as having begun to end, with the cause `lapsed`, from the instant `valid_until`, whenever its own work records it; the record MUST read `revoking` until the retained key's revocation and any other owed is confirmed, and `ended` afterwards. Only an explicit end accepted before that instant, one with the cause `lapsed` included, MUST supersede the lapse. An end arriving at or after it MUST NOT change the cause or the answer to a grant, so a first grant is refused `410 consent_lapsed`. An explicit end of a connection whose approval is not eligible MUST still answer a first grant `410 connection_withdrawn`. A recorded attempt MUST keep its answer, and the lapse MUST NOT move a deadline or permit an issuance.

#### Scenario: The lapse has been recorded

- **WHEN** a first grant arrives for an eligible approval past `valid_until`, past the window's end, with the account's paid issuance held, after the lapse was recorded
- **THEN** the account service answers `410 consent_lapsed` and closes the attempt

#### Scenario: The retained key is still to be revoked

- **WHEN** an eligible approval has lapsed and the revocation of its retained key is not confirmed
- **THEN** the standing record reads `revoking` with the cause `lapsed`, then `ended` once it is confirmed, and that key holds no other connection of the account

#### Scenario: An explicit end came first

- **WHEN** a withdrawal with the cause `lapsed` was accepted before `valid_until` and a first grant arrives after it
- **THEN** the account service answers `410 connection_withdrawn`

#### Scenario: An explicit end comes after the lapse

- **WHEN** a withdrawal arrives after an eligible approval's `valid_until`, before the lapse is recorded, and a first grant follows
- **THEN** the standing record's cause is `lapsed` and the grant is answered `410 consent_lapsed`

#### Scenario: The approval was not eligible

- **WHEN** an issuance was outstanding at `valid_until`, an explicit end is accepted afterwards and a first grant arrives under a new attempt
- **THEN** the account service answers `410 connection_withdrawn`

### Requirement: A paid grant's prerequisite is resolved apart from the attempt

The account service MUST hold the readiness key the consent names as retained before it calls for the paid key. Where issuing that prerequisite definitively fails it MUST answer the grant `502 grant_refused`, and where its outcome is unknown `503 issuance_unresolved`; either MUST close the attempt with that answer and no call for the paid key, a repeat MUST answer the same, and the attempt's key state MUST be `not_minted`, for that attempt alone. A prerequisite key whose secret the account service does not hold, its reply lost or the key not kept, MUST NOT be held by the connection: the account service MUST owe that exact key's revocation at once and hold the account until it is confirmed, MUST answer a grant still being answered `503 issuance_unresolved`, closing the attempt with no call for the paid key and its state `not_minted`, MUST NOT rewrite an answer already given, and MUST NOT issue the key again. The account service MUST record, hold and reconcile the prerequisite's issuance as an obligation of its own, under "An account's paid issuance is held until each issuance is settled by its own proof". Evidence about one issuance, `not_minted` included, MUST clear no hold but its own. Silence, elapsed time, a closed attempt or a withdrawal MUST NOT make an unknown outcome a failure or clear a hold. Reconciling a prerequisite MUST NOT change an answer recorded for an attempt, mint a paid key, or revive a standing record or a revoked key. A withdrawn connection's standing record MUST stay `revoking` while its prerequisite is unresolved, and a prerequisite key found issued for it MUST be revoked by exact id.

#### Scenario: The prerequisite definitively fails

- **WHEN** issuing the prerequisite definitively fails and the grant is repeated under the same attempt
- **THEN** the account service answers `502 grant_refused` both times, states the paid key `not_minted` and never calls for the paid key

#### Scenario: The prerequisite's outcome is unknown

- **WHEN** the prerequisite's outcome is unknown and the grant is repeated under the same attempt, before or after the prerequisite is settled
- **THEN** the account service answers `503 issuance_unresolved` each time, states the paid key `not_minted` and never calls for the paid key

#### Scenario: An issuance is in flight

- **WHEN** an attempt's prerequisite or paid call is in flight, its grant is repeated, its key state is read and a first grant arrives for another connection of the account
- **THEN** the repeat and the read answer `503 attempt_pending`, and the other grant `503 issuance_unresolved`, recording nothing

#### Scenario: One absence clears no other hold

- **WHEN** an attempt is stated `not_minted` while its prerequisite's outcome is unknown, and a first grant arrives for another connection of the account
- **THEN** the account service answers `503 issuance_unresolved` and mints nothing

#### Scenario: The prerequisite's secret is not held

- **WHEN** the prerequisite key is issued and the account service does not hold its secret
- **THEN** the grant is answered `503 issuance_unresolved`, the paid key is `not_minted`, the exact key's revocation is owed and the account is held until it is confirmed

#### Scenario: The connection is withdrawn while its prerequisite is unknown

- **WHEN** a connection is withdrawn while its prerequisite's outcome is unknown, and the prerequisite is later found issued
- **THEN** the standing record stays `revoking` and the account held until that exact key's revocation is confirmed, and only then is the standing record `ended`

### Requirement: An account's paid issuance is held until each issuance is settled by its own proof

The account service MUST hold an account's paid issuance, without a gap, from the transaction that records an attempt until that attempt is settled, and while a prerequisite's issuance is in flight or of unknown outcome. Each hold MUST be cleared only by its own proof. An attempt with no paid key issued: the account service's own record that it closed the attempt before any call for the paid key, or the key provider's definitive refusal. A paid key whose mint was answered and which was never sent: the account service's own record that the attempt carries no send mark, closed in the same transaction to any later send, the key's revocation still being owed. A paid key whose attempt is marked: a verified `acknowledged` custody status for that attempt's whole binding, or the confirmed revocation of that exact key. A call for the paid key of unknown outcome: definitive proof that nothing was issued or, for a key found issued, the confirmed revocation of that exact key. A prerequisite in flight or of unknown outcome: definitive proof that nothing was issued, or the finding of the key it issued with its secret; a key whose secret the account service does not hold, and a prerequisite of unknown outcome found issued after its connection began to end, MUST hold the account until that exact key's revocation is confirmed. A verified `sealed` status MUST clear no hold. A key the account service knows and has only to revoke, a retained key at an ordinary end included, MUST NOT by itself hold the account. A hold MUST refuse only a first grant under another attempt, and MUST NOT refuse or delay the held attempt's own call for the paid key, delivery, sealing, redemption or acknowledgement.

#### Scenario: Another connection asks before the key is sent

- **WHEN** an attempt's key is minted and not yet marked, and a first grant arrives for another connection of the account
- **THEN** the account service answers `503 issuance_unresolved` and records nothing

#### Scenario: A sealed delivery still holds the account

- **WHEN** the verified status of a marked attempt is `sealed` and a first grant arrives for another connection of the account
- **THEN** the account service answers `503 issuance_unresolved`, and judges a repeat with that hold cleared once it has verified `acknowledged`

#### Scenario: The held attempt completes

- **WHEN** an attempt holds its account's paid issuance and its key is delivered and acknowledged within its bounds
- **THEN** the hold refuses none of those steps, and a verified `acknowledged` status clears it

#### Scenario: A minted key was never sent

- **WHEN** an attempt with a minted key and no send mark is closed to sending
- **THEN** that attempt's hold is cleared, and its key is revoked by exact id, its standing record `revoking` until the revocation is confirmed

#### Scenario: A known retained key awaits its revocation

- **WHEN** a connection whose retained key was known before its end is `revoking`, nothing else of the account being unsettled, and a first grant arrives for another connection
- **THEN** the grant is not refused for that key

### Requirement: The account service states an attempt's key state only from authority

The account service MUST answer an attempt's key state without a secret: `minted` with the key's id, `revoking`, `revoked`, or `not_minted`. It MUST answer `not_minted` only for an attempt it has closed so that no later mint is possible, closing an attempt it never recorded in the transaction that answers it, and MUST answer `503 attempt_pending` for a recorded attempt not yet closed until the outcome of its call for the paid key is known. It MUST answer `revoked` only for the exact key id its provider confirmed.

#### Scenario: An attempt was never recorded

- **WHEN** the key state of an attempt the account service never recorded is read, and a mint request under that attempt arrives afterwards
- **THEN** the account service answers `not_minted`, and the later request mints nothing

#### Scenario: The provider's outcome is unknown

- **WHEN** the key state is read while the outcome of the call for the paid key is unknown
- **THEN** the account service answers `503 attempt_pending` and never `not_minted`

### Requirement: The account service delivers the paid key in a request to one fixed peer

The account service MUST deliver the key only in one signed request, as the role `connection-delivery` under the transfer signer, to the one preconfigured connection-service endpoint over an authenticated, encrypted channel whose certificate it verifies before it sends, following no redirect and never to an address a request names. The body MUST be the attempt's whole binding, the key's id and the secret. The account service MUST send only while both the approval and the window hold, MUST keep the secret only in the memory of the request it sends, and MUST NOT persist, queue or log it or mint again after a lost or ambiguous delivery. Where an exact repeat is answered `exact_retry_outcome_unknown`, it MUST read the custody status, and MUST send the same payload again from the same memory, under a new request id and the same attempt, only on an authenticated `awaiting` for that binding, within both bounds and with the connection not withdrawn.

#### Scenario: The paid grant is delivered and repeated

- **WHEN** the account service delivers a minted key and repeats the same request exactly
- **THEN** the receipt is the same and secretless, no second key exists, and no answer of the account service carries the secret

#### Scenario: A delivery is addressed elsewhere

- **WHEN** a request names another address, or the preconfigured endpoint answers a redirect
- **THEN** the account service sends nothing there

#### Scenario: A first delivery attempt crashed

- **WHEN** an exact repeat is answered `exact_retry_outcome_unknown` and the custody status is `awaiting` within both bounds
- **THEN** the account service sends the same payload again from memory under a new request id and the same attempt, and when the status is any other state or cannot be verified, sends nothing

#### Scenario: The delivery overtakes the mint answer

- **WHEN** a delivery reaches the connection service before the mint answer does, or after the mint answer was lost
- **THEN** the account service delivers the same key id the grant holds, and needs no mint answer to have been received first

### Requirement: A possibly delivered key is revoked only on authoritative evidence

The account service MUST durably mark an attempt before its first send. It MUST revoke at once, by exact id, a key whose attempt carries no mark and will not be sent. For a marked attempt it MUST revoke only on the connection service's authenticated custody status `fenced` or `withdrawn` for the attempt's whole binding, or because the connection was withdrawn. It MUST learn `fenced` by asking the connection service to fence that exact attempt, in a request under the transfer signer naming the whole binding. Until a marked attempt has a verified `acknowledged`, `fenced` or `withdrawn` status, or its exact key's revocation is confirmed, it MUST reconcile it by reading the signed status, at the latest when a report for it arrives, repeating at a bounded interval with backoff while the obligation stands; a verified `sealed` status proves delivery for a report and MUST NOT end the reads. It MUST NOT fence while it may still send, and a read MUST send, mint and renew nothing. A status that names a key id MUST name the attempt's; one whose key id is null, admitted only in `awaiting` and `fenced`, is compared on the rest of the binding, and a `sealed`, `acknowledged` or `withdrawn` status without a key id MUST be refused. Every refusal of a delivery or a fence, `malformed_request` included, MUST be taken to prove nothing about the attempt. In an ending connection, a confirmed, authoritative revocation of the exact key MUST end the read and fence duties for that key alone, and MUST NOT discharge any other issuance, cleanup, standing or reporting obligation. A spent retry budget, silence, elapsed time, a refusal, `awaiting`, `sealed`, or an answer that does not verify or whose binding differs MUST revoke nothing and MUST clear no hold on later issuance.

#### Scenario: The account service loses a delivery

- **WHEN** the account service's memory of a sent secret is lost and the connection service answers the fence `fenced`
- **THEN** the account service revokes the key by exact id until confirmed, mints none automatically, and mints another only after a new approval

#### Scenario: A receipt is lost and a report arrives

- **WHEN** a marked attempt's receipt was lost and a report arrives for it
- **THEN** the account service reads the signed status, answers `503 delivery_unresolved` until it holds one, and records the repeated report once delivery is proven

#### Scenario: A sealed attempt is read until it is settled

- **WHEN** a marked attempt's verified status is `sealed`, and a later read answers `acknowledged` or `withdrawn`
- **THEN** the account service keeps reading after the first, and on the second stops, clearing the hold for `acknowledged` and revoking the exact key for `withdrawn`

#### Scenario: A withdrawn status names no key

- **WHEN** a status states `withdrawn` with a null key id
- **THEN** it is refused and is evidence of nothing

#### Scenario: The delivery had been sealed

- **WHEN** a receipt was lost and the fence is answered `sealed` or `acknowledged`
- **THEN** the account service revokes nothing

#### Scenario: A withdrawn connection's key is confirmed revoked

- **WHEN** a marked attempt with no verified status belongs to a withdrawn connection and the exact key's revocation is confirmed
- **THEN** the account service stops reading and fencing for that key, and every other obligation of the connection and account stands

#### Scenario: The connection service is silent

- **WHEN** neither the custody status nor the fence is answered and the window has passed
- **THEN** the account service revokes nothing, keeps the hold, and asks again

### Requirement: The account service orders acknowledgement reports against a withdrawal

The account service MUST accept the connection service's report of an acknowledgement, naming the connection, the standing record, the details digest, the kind (`installed` or `verified`) and the instant recorded, for paid and introductions connections alike, and MUST answer `{recorded, standing}`: `recorded` the furthest kind it has ever recorded for the connection, `installed` then `verified`, or null, and `standing` that record as it is. It MUST judge a report in one transaction, ordered against any withdrawal, after admission, the body, `connection_not_found` and `consent_mismatch`: first, a paid connection definitely issued no key, no attempt holding a key or an unknown outcome, MUST be answered `409 grant_missing` and closed to later grants in that transaction; otherwise, where the standing record has begun to end, it MUST answer what was already recorded and record nothing new; otherwise an active paid connection whose delivery is not proven MUST be answered `503 delivery_unresolved` with nothing recorded; otherwise it MUST record forward only. A report's answer MUST NOT be taken to confirm a revocation, close an attempt or discharge a cleanup. In that transaction, where it records `verified` for a replacement it MUST begin the replaced connection's retirement in the same transaction. It MUST NOT end an introductions connection, or a paid one whose key may have been delivered, by a timer or for loss of contact with the connection service.

#### Scenario: A withdrawal comes before the report

- **WHEN** a replacement is withdrawn and its `verified` report arrives afterwards
- **THEN** the account service records nothing, answers the replacement's ending standing record, and keeps the replaced connection `active`

#### Scenario: The report comes first

- **WHEN** a replacement's `verified` report is recorded
- **THEN** the account service answers `verified`, keeps the replacement `active`, and moves the replaced connection to `revoking` with the cause `replaced`

#### Scenario: A report arrives after an end with delivery unproven

- **WHEN** a report arrives for a paid connection whose standing record has begun to end and whose delivery was never proven
- **THEN** the account service answers what was already recorded with the ending standing record, and not `503 delivery_unresolved`

#### Scenario: An earlier kind arrives late

- **WHEN** an `installed` report arrives after `verified` was recorded
- **THEN** the account service answers `verified` and changes nothing

#### Scenario: A recorded report is repeated after an end

- **WHEN** a replacement's `verified` report was recorded, the replacement is withdrawn afterwards, and the report is repeated
- **THEN** the account service answers `recorded` `verified` with the ending standing record, and neither records anything nor retires or revives any connection again

#### Scenario: No report arrives

- **WHEN** no acknowledgement of an introductions connection is reported within any time
- **THEN** the account service keeps its standing record `active`

### Requirement: The account service relays Arkhai payments' signed readiness verbatim

The account service MUST hold the payee-only readiness key the consent names as retained and MUST NOT deliver it. It MUST answer the connection service's readiness request with Arkhai payments' signed, self-contained answer verbatim, inside its own signed answer, and MUST state no readiness of its own. Where it has no such answer it MUST refuse.

#### Scenario: A readiness answer is relayed

- **WHEN** the connection service asks a paid connection's readiness
- **THEN** the account service answers Payments' signed answer byte for byte inside its own, and no key

#### Scenario: Payments does not answer

- **WHEN** the account service gets no signed answer from Payments
- **THEN** the account service answers `503 payout_readiness_unavailable` and never a state

### Requirement: A switched-off account service still ends the connections it holds

Switched off for storefront connections, the account service MUST accept no consent request, approval or new grant and MUST send no delivery and relay no readiness. It MUST refuse a consent request and a first grant `503 storefront_connections_off`, recording nothing; a recorded attempt answers its record. It MUST keep serving, to the connection service it pins and for connections it already holds, the consent-state read, the key-state read, the acknowledgement report and the withdrawal, beside the seller's own withdrawal, and MUST keep its revocations running. None of these MUST carry a secret.

#### Scenario: The seller withdraws while it is off

- **WHEN** the seller withdraws a connection while the account service is switched off for new ones
- **THEN** the account service's consent-state read answers the withdrawal

#### Scenario: A grant is requested while it is off

- **WHEN** a consent request or a mint request arrives while it is switched off
- **THEN** the account service refuses it `503 storefront_connections_off`, records nothing and mints nothing

### Requirement: A key fingerprint is computed for display and authorizes nothing

The identity kit MUST give one function computing a display fingerprint of a storefront principal and of a connection's client key: the first 80 bits, in Crockford base 32 as four groups of four, of the SHA-256 of the framed label, scheme and identifier, the label being `arkhai.storefront-principal.v1` or `arkhai.storefront-client-key.v1`. The client-key digest MUST be the whole of that SHA-256 in unpadded base64url. No message of this wire MUST carry a fingerprint, and no check of a message MUST compare one. The account service MUST show on `/connect`, computed from the request, the storefront principal's whole fingerprint and the first three groups of the client key's, MUST NOT show the client key's last group anywhere, MUST tell the seller to read that group from the CLI that started the connection, and MUST admit an approval only with that group typed. A wrong or absent group MUST refuse the approval, change nothing and count against the entry attempt limit. Approval MUST be enabled only once the CLI's display of the fingerprints is reviewed.

#### Scenario: A client key's fingerprint is computed

- **WHEN** the vectors' client key is framed and hashed
- **THEN** its digest and its fingerprint equal the committed values

#### Scenario: The typed group is wrong or absent

- **WHEN** a seller approves without typing the client key's last group, or types another
- **THEN** the account service refuses the approval, changes nothing, counts the attempt and never states the expected group

#### Scenario: Two identities share a fingerprint

- **WHEN** a binding names an identity whose fingerprint equals the recorded one's and whose digest or principal does not
- **THEN** the binding is refused

## MODIFIED Requirements

### Requirement: A signing service reads its credential from a file its configuration names

Every signing service — each registry, each storefront, the provisioning service and the storefront connection service — MUST read its own signing credential from a file whose path its configuration names, reading it only to construct its signer, and MUST refuse to start when the file cannot be read or the credential it holds does not sign as the configured principal. The credential MUST NOT be a setting itself: configuration holds only the path. The connection service MUST read the keyset that seals its delivery from a file its configuration names in the same way. A deployment that mounts the credential from a Secret MUST render the path from the mount. A storefront or the provisioning service MUST refuse to start when `ARKHAI_IDENTITY_CREDENTIAL` is set in its environment, naming the setting that replaced it.

#### Scenario: A storefront starts from its credential file

- **WHEN** a storefront's configuration names `Identity.credential_file` and the file holds the credential of its configured principal
- **THEN** the storefront starts and signs as that principal, and no settings read, dump, or log holds the credential

#### Scenario: The credential file holds another key

- **WHEN** the named file holds a credential that does not sign as the configured principal
- **THEN** the service refuses to start, naming the mismatch and not the credential

#### Scenario: The retired variable is still set

- **WHEN** a provisioning service or storefront starts with `ARKHAI_IDENTITY_CREDENTIAL` set in its environment
- **THEN** it refuses to start, naming `credential_file` as the setting that replaced it

#### Scenario: A chart deploys a storefront from its existing values

- **WHEN** a storefront release's values name `identity.credentialSecret` and state no credential path
- **THEN** the chart mounts that Secret key read-only as a file, renders its path into the storefront's configuration, and sets no `ARKHAI_IDENTITY_CREDENTIAL`

#### Scenario: The connection service's keyset is unreadable

- **WHEN** the connection service starts and the file its configuration names for its sealing keyset cannot be read
- **THEN** it refuses to start, naming the setting and not the keyset
