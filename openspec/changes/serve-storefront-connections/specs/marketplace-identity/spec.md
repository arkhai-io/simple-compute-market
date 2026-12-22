## ADDED Requirements

### Requirement: The account service's storefront-connection consent request binds whole identities

The account service MUST accept a storefront connection's consent request only over an authenticated, encrypted channel, signed under the version 3 profile by the one connection-service principal it pins, as the role `connection-service`, to an audience dedicated to it; the role MUST be distinct from every existing role and carry no seller authority, and the caller MUST NOT be the BFF caller, a buyer certificate or an account key. The request MUST carry one typed detail, `arkhai.storefront-connection.v1`, naming the connection, the storefront's name, base URL, complete principal and full client-key digest, the case, the registries, the credentials with their permissions, the permissions the account service retains and never delivers, and any replacement. The detail MUST have one spelling: registries in ascending order without duplicates, one `registry-write` credential per registry in that order, then `payments` in a paid request, and the permissions in their published order; another spelling or an undefined member MUST be refused `422 malformed_request`. Its digest MUST be the unpadded base64url SHA-256 of its RFC 8785 canonical JSON, the retained permissions included. SCM publishes this wire as synthetic, reviewed producer vectors through the identity kit, and a service consuming it MUST adopt it only through the account service's reviewed publication of an implementation that replays them. The wire MUST NOT widen the buyer certificate, the account key or a buyer login or BFF grant, and MUST put no account certificate on the storefront.

#### Scenario: A detail is spelled another way

- **WHEN** a consent request names its registries out of order, repeats one, or carries an undefined member
- **THEN** the producer's vectors show it refused `422 malformed_request`

#### Scenario: A retained permission is changed

- **WHEN** two details differ only in the retained permission
- **THEN** the producer's vectors show two different digests

#### Scenario: A detail names a fingerprint in place of an identity

- **WHEN** a consent request carries a fingerprint and not the complete principal or the full client-key digest
- **THEN** the producer's vectors show it refused

### Requirement: A pending consent answers its first user code again and issues no device code

The account service MUST answer a consent request `{user_code, verification_uri, expires_at, interval}` and MUST issue no device code. An exact repeat by the same authenticated caller while the consent is pending MUST answer the first user code, verification URI and expiry, and MUST extend no deadline; once the consent is no longer pending, a repeat MUST answer its state with no code; a request for the same connection with another body MUST be refused `409 consent_mismatch`. The account service MUST bound the code's life, the attempts to enter it and the consent requests it accepts from a caller. It MUST keep the pending code only under its established storage protection, never as durable plaintext, and MUST NOT write it to a log, an audit record or a replay record. A user code alone MUST grant nothing: approval MUST need the seller's sign-in on the `/connect` page behind the existing login, the typed fingerprint match and an explicit decision.

#### Scenario: A pending consent is repeated

- **WHEN** the connection service repeats a pending consent request exactly
- **THEN** the producer's vectors show the same user code, verification URI and expiry, and no device code

#### Scenario: Another caller or another body asks for the code

- **WHEN** a request for a pending consent is signed by another principal, or names the same connection with another body
- **THEN** the producer's vectors show it refused and no user code answered

#### Scenario: A decided consent is repeated

- **WHEN** a consent request is repeated after its approval, denial or expiry
- **THEN** the producer's vectors show its state and no user code

### Requirement: The consent record and the transfers are signed by separate, purpose-bound keys

The account service MUST sign the consent record, and its answers to the connection service, with a dedicated consent signer, and MUST sign a delivery, a fence and a custody-status read with a dedicated transfer signer. The two MUST be distinct from each other, from the login issuer keys and from its custody signer, and neither MUST sign what the other does. The consent record MUST be a compact JWS of type `arkhai-storefront-consent+jws` naming its format, the connection service as audience, the consenting account, the approval, the standing record, the request's details whole, the approval instant and its exclusive end, 600 seconds later. A record whose details differ from the request's in any member MUST be refused. A consent for a replacement MUST be approved only by the account that owns the replaced connection.

#### Scenario: A consent names more than the request

- **WHEN** a consent record's details name a credential, registry or permission the request did not
- **THEN** the producer's vectors show the record refused and nothing issued

#### Scenario: A replacement is approved by another account

- **WHEN** a consent for a replacement is approved by an account other than the one that owns the replaced connection
- **THEN** the producer's vectors show the replacement refused

#### Scenario: A record is signed by another of the account service's keys

- **WHEN** a consent record is signed by a login issuer key or by the transfer signer
- **THEN** the producer's vectors show the record refused

#### Scenario: A delivery is signed by the consent signer

- **WHEN** a delivery, a fence or a custody-status read is signed by the consent signer
- **THEN** the producer's vectors show it refused

### Requirement: The account service answers one signed consent-state read

The account service MUST answer one signed consent-state read, for the consent's whole life, carrying the approval's state (`pending`, `approved`, `denied`, `expired`) with its bounds, the standing record's state (`active`, `revoking`, `ended`) and the consent record, with the instant read and the answer's validity. A standing record that is not `active` MUST carry its cause: `withdrawn`, `disconnected`, `replaced`, `lapsed` or `failed`. `ended` MUST mean every revocation the account service owes is confirmed. The approval MUST bound every mint, every transfer of a secret and the first successful poll, and MUST NOT be renewed or reused; the standing record MUST authorize no later issuance. No other read or signal MUST carry a consent's state.

#### Scenario: A withdrawal is read

- **WHEN** the seller withdraws the standing record
- **THEN** the producer's vectors show the read answering `revoking` and then `ended`, each with the cause `withdrawn`, and no second signal

#### Scenario: A pending consent is read too often

- **WHEN** a pending consent is read again sooner than its interval
- **THEN** the producer's vectors show `slow_down`

### Requirement: The connection service ends a connection by one withdrawal with its cause

The account service MUST accept from the connection service a withdrawal naming the connection, the standing record, the details digest and a cause, `disconnected`, `lapsed` or `failed`, and MUST revoke by exact id every key it holds for that connection. The withdrawal MUST end that connection alone. A cause only the seller or a replacement gives, `withdrawn` or `replaced`, MUST be refused from the connection service.

#### Scenario: A failed connection is ended

- **WHEN** the connection service withdraws a connection with the cause `failed`
- **THEN** the producer's vectors show its standing record `revoking` and then `ended` with that cause, and no other connection changed

#### Scenario: The connection service states the seller's cause

- **WHEN** the connection service sends a withdrawal with the cause `withdrawn`
- **THEN** the producer's vectors show it refused and nothing changed

### Requirement: The account service mints a restricted paid grant once per attempt, bound to the exact grant

The account service MUST record the connection service's attempt id before it calls its key provider, MUST mint at most once per attempt, and MUST mint only after the connection service's request and only while both the approval and the window hold, judging the window on its own clock as the earlier of the stated start and the request's arrival, plus 600 seconds, exclusive. The binding — the attempt, connection, approval, payee, permission digest, the storefront's complete principal, the client-key digest and the window's start and end — MUST equal the account service's own record of the grant or the request MUST be refused. It MUST answer without a secret, with the key's id once minted. A repeat under the same attempt MUST answer the attempt's record and mint nothing. While the provider's outcome is unknown it MUST answer the non-final `503 attempt_pending`, never a refusal or `not_minted`. Another attempt for the connection MUST be refused while an attempt is not proven to have issued nothing.

#### Scenario: A lost mint request is repeated

- **WHEN** the connection service repeats a mint request under the same attempt id
- **THEN** the producer's vectors show the attempt's record answered, no second key, and no secret in the answer

#### Scenario: A mint is requested outside a bound

- **WHEN** a mint is requested at or after the approval's end or the window's end
- **THEN** the producer's vectors show no mint

#### Scenario: Another attempt follows an uncertain one

- **WHEN** a mint is requested under a new attempt id while an earlier attempt's outcome is unknown
- **THEN** the producer's vectors show it refused `503 issuance_unresolved` and nothing minted

### Requirement: The account service states an attempt's key state only from authority

The account service MUST answer an attempt's key state without a secret: `minted` with the key's id, `revoking`, `revoked`, or `not_minted`. It MUST answer `not_minted` only for an attempt it has closed so that no later mint is possible, closing an attempt it never recorded in the transaction that answers it, and MUST answer `503 attempt_pending` while the provider's outcome is unknown. It MUST answer `revoked` only for the exact key id its provider confirmed.

#### Scenario: An attempt was never recorded

- **WHEN** the key state of an attempt the account service never recorded is read, and a mint request under that attempt arrives afterwards
- **THEN** the producer's vectors show `not_minted`, and the later request mints nothing

#### Scenario: The provider's outcome is unknown

- **WHEN** the key state is read while the provider's outcome is unknown
- **THEN** the producer's vectors show `503 attempt_pending` and never `not_minted`

### Requirement: The account service delivers the paid key in a request to one fixed peer

The account service MUST deliver the key only in one signed request, as the role `connection-delivery` under the transfer signer, to the one preconfigured connection-service endpoint over an authenticated, encrypted channel whose certificate it verifies before it sends, following no redirect and never to an address a request names. The body MUST be the attempt's whole binding, the key's id and the secret. The account service MUST send only while both the approval and the window hold, MUST keep the secret only in the memory of the request it sends, and MUST NOT persist, queue or log it or mint again after a lost or ambiguous delivery. Where an exact repeat is answered `exact_retry_outcome_unknown`, it MUST read the custody status, and MUST send the same payload again from the same memory, under a new request id and the same attempt, only on an authenticated `awaiting` for that binding, within both bounds and with the connection not withdrawn.

#### Scenario: The paid grant is delivered and repeated

- **WHEN** the account service delivers a minted key and repeats the same request exactly
- **THEN** the producer's vectors show the same secretless receipt, no second key, and no answer of the account service carrying the secret

#### Scenario: A delivery is addressed elsewhere

- **WHEN** a request names another address, or the preconfigured endpoint answers a redirect
- **THEN** the producer's vectors show nothing sent there

#### Scenario: A first delivery attempt crashed

- **WHEN** an exact repeat is answered `exact_retry_outcome_unknown` and the custody status is `awaiting` within both bounds
- **THEN** the producer's vectors show the same payload delivered again from memory under a new request id and the same attempt, and when the status is any other state or cannot be verified, nothing delivered

#### Scenario: The mint answer was lost

- **WHEN** a mint answer is lost and the key's id is taken from the account service's key-state read
- **THEN** the producer's vectors show the delivery compared against that id and not refused for lack of one

### Requirement: A possibly delivered key is revoked only on authoritative evidence

The account service MUST durably mark an attempt before its first send. It MUST revoke at once, by exact id, a key whose attempt carries no mark and will not be sent. For a marked attempt it MUST revoke only on the connection service's authenticated custody status `fenced` or `withdrawn` for the attempt's whole binding, or because the connection was withdrawn. It MUST learn `fenced` by asking the connection service to fence that exact attempt, in a request under the transfer signer naming the whole binding. Silence, elapsed time, a refusal, `awaiting`, `sealed`, or an answer that does not verify or whose binding differs MUST revoke nothing and MUST clear no hold on later issuance.

#### Scenario: The account service loses a delivery

- **WHEN** the account service's memory of a sent secret is lost and the connection service answers the fence `fenced`
- **THEN** the producer's vectors show the key revoked by exact id and confirmed, no automatic mint, and a replacement only after a new approval

#### Scenario: The delivery had been sealed

- **WHEN** a receipt was lost and the fence is answered `sealed` or `acknowledged`
- **THEN** the producer's vectors show nothing revoked

#### Scenario: The connection service is silent

- **WHEN** neither the custody status nor the fence is answered and the window has passed
- **THEN** the producer's vectors show nothing revoked, the hold kept, and the question asked again

### Requirement: The account service orders acknowledgement reports against a withdrawal

The account service MUST accept the connection service's report of an acknowledgement, naming the connection, the standing record, the details digest, the kind (`installed` or `verified`) and the instant recorded, for paid and introductions connections alike, and MUST answer the latest kind it recorded and the standing record's state. It MUST order a report and a withdrawal in one transaction: where the standing record had begun to end it MUST record nothing and say so; where it records `verified` for a replacement it MUST begin the replaced connection's retirement in the same transaction. It MUST NOT end an introductions connection, or a paid one whose key may have been delivered, by a timer or for loss of contact with the connection service.

#### Scenario: A withdrawal comes before the report

- **WHEN** a replacement is withdrawn and its `verified` report arrives afterwards
- **THEN** the producer's vectors show nothing recorded, the replacement's standing record ending, and the replaced connection still `active`

#### Scenario: The report comes first

- **WHEN** a replacement's `verified` report is recorded
- **THEN** the producer's vectors show `verified` answered, the replacement `active`, and the replaced connection `revoking` with the cause `replaced`

#### Scenario: No report arrives

- **WHEN** no acknowledgement of an introductions connection is reported within any time
- **THEN** the producer's vectors show its standing record still `active`

### Requirement: The account service relays Arkhai payments' signed readiness verbatim

The account service MUST hold the payee-only readiness key the consent names as retained and MUST NOT deliver it. It MUST answer the connection service's readiness request with Arkhai payments' signed answer verbatim, inside its own signed answer, and MUST state no readiness of its own. Where it has no such answer it MUST refuse.

#### Scenario: A readiness answer is relayed

- **WHEN** the connection service asks a paid connection's readiness
- **THEN** the producer's vectors show Payments' answer byte for byte, verifiable under Payments' own signer, and no key

#### Scenario: Payments does not answer

- **WHEN** the account service gets no signed answer from Payments
- **THEN** the producer's vectors show a refusal and never a state

### Requirement: A switched-off account service still ends the connections it holds

Switched off for storefront connections, the account service MUST accept no consent request, approval or grant and MUST send no delivery and relay no readiness. It MUST keep serving, to the connection service it pins and for connections it already holds, the consent-state read, the key-state read, the acknowledgement report and the withdrawal, beside the seller's own withdrawal, and MUST keep its revocations running. None of these MUST carry a secret.

#### Scenario: The seller withdraws while it is off

- **WHEN** the seller withdraws a connection while the account service is switched off for new ones
- **THEN** the producer's vectors show the consent-state read answering the withdrawal

#### Scenario: A grant is requested while it is off

- **WHEN** a consent request or a mint request arrives while it is switched off
- **THEN** the producer's vectors show it refused and nothing minted

### Requirement: A key fingerprint is computed for display and authorizes nothing

The identity kit MUST give one function computing a display fingerprint of a storefront principal and of a connection's client key: the first 80 bits, in Crockford base 32 as four groups of four, of the SHA-256 of the framed label, scheme and identifier, the label being `arkhai.storefront-principal.v1` or `arkhai.storefront-client-key.v1`. The client-key digest MUST be the whole of that SHA-256 in unpadded base64url. No message of this wire MUST carry a fingerprint, and no check of a message MUST compare one. The account service MUST show both on `/connect`, computed from the request, and MUST admit an approval only with the last group of the client key's fingerprint typed by the seller.

#### Scenario: A client key's fingerprint is computed

- **WHEN** the vectors' client key is framed and hashed
- **THEN** its digest and its fingerprint equal the committed values

#### Scenario: Two identities share a fingerprint

- **WHEN** a binding names an identity whose fingerprint equals the recorded one's and whose digest or principal does not
- **THEN** the producer's vectors show the binding refused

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
