## ADDED Requirements

### Requirement: Every connection request and answer is signed

The connection service MUST admit a storefront route only when the request is signed under the version 3 profile by the storefront principal its connection names, as `Market-Role: seller`, with the service's principal in its audience. Every answer, a refusal of an identified request included, MUST be signed by the service's principal under the version 3 response profile, bound to its request, carry `validUntil` and be sent `no-store`. The service MUST NOT be assigned a seller role and MUST NOT carry a role on its answers; its own requests to the account service MUST be signed as the role `connection-service`, and it MUST admit a delivery route only signed by the account service's transfer signer, the delivery principal it pins, as the role `connection-delivery`, each role distinct from every existing role and carrying no seller authority. A request signed too long ago MUST be refused `request_stale`.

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

A start MUST request the account service's consent to the exact connection, storefront name, base URL, complete principal and full client-key digest, case, registries, credentials, retained permissions and any replacement, and MUST answer the consent's user code and verification URI. The service MUST issue nothing without a consent record it verifies under the dedicated connection-consent signer it pins, a key distinct from the account login issuer keys and from the transfer signer, MUST refuse a record whose details differ from its request's in any member, MUST issue only while the approval's validity holds, and MUST issue nothing the consent does not name. It MUST judge the approval's end earlier by its configured clock tolerance, never later, and MUST NOT judge the approval instant on its own clock, which the account service judges. The approval MUST bound every mint, every transfer of a secret to the service and the first successful poll alone, MUST state the origin of its validity and MUST NOT be renewed or reused; the standing record MUST be the seller's approval and provenance for an already-connected storefront and its withdrawal, and MUST NOT authorize a later mint, replacement or credential. The consent's account MUST be the connection's approver and payee. The service MUST send one consent request per connection, under one request id and `Market-Request-Origin`, and MUST repeat only that request. The account service's `consent_requests_limited` MUST be answered `429 starts_limited`, and its `consent_code_unavailable`, `storefront_connections_off` and `paid_connections_unavailable` `503 storefront_connection_unavailable`, an earlier device code standing.

#### Scenario: A start is repeated while pending

- **WHEN** a storefront repeats a pending start
- **THEN** the service repeats the same consent request, under the same request id and origin, and signs no other

#### Scenario: The account service accepts no more requests

- **WHEN** the account service answers a consent request `consent_requests_limited`
- **THEN** the start is answered `429 starts_limited`

#### Scenario: The account service cannot answer the code

- **WHEN** a repeated consent request is answered `consent_code_unavailable`, `storefront_connections_off` or `paid_connections_unavailable`
- **THEN** the start is answered `503 storefront_connection_unavailable` and the earlier device code stands

#### Scenario: The seller denies

- **WHEN** the account service reports the consent denied
- **THEN** the next poll answers `access_denied` and nothing is issued

#### Scenario: The approval lapses before the set is complete

- **WHEN** an approval's validity ends while one credential of its set is still unissued
- **THEN** nothing is delivered, every open attempt is withdrawn, every minted key is revoked by exact id, and the connection ends `expired` once each issuer confirms

#### Scenario: A verified connection's approval has expired

- **WHEN** the approval's validity has ended and the connection is `verified`
- **THEN** the connection keeps working, nothing new is minted under it, and only a withdrawal of the standing record, a disconnect or an issuer's own expiry or revocation ends its credentials

#### Scenario: A record's details differ

- **WHEN** a consent record names a principal, client-key digest, registry, credential or retained permission other than the request's
- **THEN** the service refuses the record and issues nothing

### Requirement: A connection's set is delivered once, all or nothing

The first poll proven by both the storefront principal and the connection's client key, after every consented credential is issued, MUST deliver the whole set, and a poll MUST NOT deliver part of it. Only an exact repeat of that poll, with both proofs, within 600 seconds of the window's start and before an acknowledgement moves the connection, MUST recover the same sealed outcome; every other poll after delivery MUST be refused `410 redemption_closed`. A recovery, a repeat or a later issuance MUST NOT restart the window or widen the set. The window's start MUST be one instant, recorded before the first issuance attempt's call as the earliest possible mint, and the window MUST end 600 seconds after it whatever the approval's validity; a mint or delayed grant MUST NOT happen beyond the approval's validity or the window. The window MUST be judged on the service's own clock, and each bound MUST be exclusive: an instant equal to it is late.

#### Scenario: The approval expires before the first acknowledgement

- **WHEN** the approval's validity ends after delivery and before the window's start plus 600 seconds, and the storefront's first acknowledgement arrives before that instant
- **THEN** the acknowledgement is accepted, and the approval's expiry gave no secret access, mint or remint and extended nothing

#### Scenario: An acknowledgement arrives at the boundary

- **WHEN** the first acknowledgement arrives exactly 600 seconds after the window's start
- **THEN** it is late, and the connection lapses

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

Every issuer attempt MUST be recorded under an issuer-owned identity before its call. A lost or failed reply MUST be resolved only by an authoritative receipt and exact revocation, or by withdrawal once the approval lapses, never by a timer, a name, an empty answer or a list of keys, and a lost or ambiguous delivery of the restricted payments key MUST NOT be repeated for its secret or minted again automatically. A receipt with no secret MUST NOT be delivered, and its key MUST be revoked by exact id, confirmed, before another attempt for that credential. At most one live key MUST exist per consented credential. A new attempt after the window MUST require proof of revocation or of terminal non-issuance and a valid authority, and after the approval expires MUST require a new start and a fresh approval; absence from an issuer's key list and the passing of a timer MUST NOT resolve an uncertain operation. A registry issuance or mint request, new or repeated, MUST be sent only while the approval and the window hold, the service is on and a fresh verified state shows the standing record `active`; otherwise an unknown outcome MUST be resolved by withdrawal and revocation alone. A grant refused `grant_refused`, `consent_lapsed`, `grant_window_lapsed` or `paid_connections_not_offered` MUST end the connection with no further attempt, every other key revoked and the withdrawal's cause `failed`, polls answering `503 issuance_unresolved` until the revocations are confirmed and then `expired_token`; a seller's withdrawal before delivery MUST end it with polls answering `access_denied` once confirmed. An attempt the account service's fence moved to `fenced` while its connection is live MUST end the connection in the same way, by the service's next poll or recovery step. A grant answered `storefront_connections_off`, `paid_connections_unavailable`, `consent_not_approved`, `issuance_unresolved`, `grant_in_progress`, `grant_exists`, `grant_closed` or `consent_mismatch` MUST prove nothing: polls MUST answer `503 issuance_unresolved`, the service MAY repeat the grant only under the same attempt and while every condition of a mint request holds, MUST NOT open another attempt because of it, and MUST settle the attempt by its key state once it will not send again. A refusal not given for an operation MUST be taken to prove nothing. A failed paid attempt MUST be closed only when the account service's key state is `revoked` for the exact key id, or `not_minted`; a non-final answer MUST be asked again and MUST prove nothing.

#### Scenario: A registry mint's reply is lost

- **WHEN** a registry issuance `PUT` gets no answer while consent holds
- **THEN** the service repeats it under the same issuance id, which resolves the outcome and answers a receipt without a secret, revokes that key by exact id and, once the revocation is confirmed, issues a new attempt under a new issuance id only while the approval holds and the window runs

#### Scenario: A repeat answers a receipt

- **WHEN** a repeated issuance answers a receipt without a secret
- **THEN** the service revokes that key by exact id and starts a new attempt only after the revocation is confirmed

#### Scenario: The grant is refused for good

- **WHEN** the account service answers a mint request `grant_refused`
- **THEN** no further attempt is made, every minted key is revoked by exact id, and polls answer `expired_token` once each revocation is confirmed

#### Scenario: The account service fences a live connection's attempt

- **WHEN** the account service's fence moves an `awaiting` attempt to `fenced` while its connection is live and undelivered
- **THEN** the service ends the connection, its withdrawal's cause `failed`, and polls answer `expired_token` once each revocation is confirmed

#### Scenario: The grant is answered unresolved

- **WHEN** the account service answers a mint request `issuance_unresolved` until the window ends
- **THEN** no other attempt is opened, polls answer `503 issuance_unresolved`, and at the window's end the connection ends as an incomplete set, its paid attempt closed only on the account service's key state

#### Scenario: A withdrawal is read before a repeat

- **WHEN** an issuance's outcome is unknown and the fresh state read shows the standing record ending
- **THEN** no issuance request is sent again, and the attempt is resolved by withdrawal

#### Scenario: A set cannot complete within the window

- **WHEN** one credential is still unresolved when the window from the earliest mint ends
- **THEN** every partial grant is revoked by exact id, no copy of a secret is kept, polls answer `503 issuance_unresolved` while a revocation is unconfirmed, and nothing is minted by retrying without a new start and a fresh approval

#### Scenario: An incomplete set's revocations are confirmed

- **WHEN** every partial grant's revocation is confirmed by its issuer
- **THEN** the connection ends `expired` and polls answer `expired_token`

#### Scenario: A failed paid attempt is closed

- **WHEN** a connection with a paid attempt fails and the account service answers `503 attempt_pending`, then `revoked` for the attempt's exact key id
- **THEN** the connection stays unresolved on the first answer and closes only on the second

#### Scenario: The service restarts between an issuer's answer and the poll

- **WHEN** the service restarts after recording an issuer's answer and before the storefront polls
- **THEN** the next poll resumes from the recorded attempts and mints nothing again

### Requirement: Registry keys are minted only through a scoped issuer principal

The service MUST mint a dedicated write key per connection per consented registry only through the issuance operations of the registry's reviewed publication, as a signed issuer principal admitted to issuance, withdrawal and exact-key revocation alone, MUST bind each issuance id to one verified registry authority, stated as that publication states it, and MUST NOT hold a registry administrator secret or call the manual mint. Each issuable registry MUST be pinned by configuration with its name, origin, authority and principal; a consented name MUST resolve only through its pin, and an answer MUST be verified under the pinned principal. A registry's refusal of a first issuance for the issuer's live-key limit MUST be taken as nothing minted: polls MUST answer `503 issuance_unavailable`, the same issuance id MAY be retried within the window, and a set still incomplete at the window's end MUST end as an incomplete set. Every surface MUST call the key dedicated, never bound. A start naming a registry with no pin MUST be refused `registry_not_issuable`.

#### Scenario: A start names a registry without an issuer

- **WHEN** a start names a registry the service is not configured to issue for
- **THEN** it is refused `400 registry_not_issuable`, naming the registry

#### Scenario: The issuer is at its key limit

- **WHEN** a registry refuses a first issuance because the issuer's live keys are at its bound
- **THEN** no key is recorded, polls answer `503 issuance_unavailable`, and the set completes if a retry under the same issuance id mints within the window

### Requirement: Only a paid connection receives the restricted payments grant, delivered in a request

A `paid` connection MUST receive the account service's restricted key for the consenting account, with exactly `transactions:read`, `transactions:attach`, `events:start`, `events:stop`, `events:reverse`, `balances:read`, `cases:read`, `cases:file` and `cases:append`, and an empty permission list MUST never be requested. An `introductions` connection MUST receive no payments or mediation key. The service MUST NOT hold a credential able to mint a key for another account. The service MUST record an attempt id, the window's start and the grant's binding — the connection, the approval, the payee, the permission digest, the storefront's complete principal, the client-key digest and the window's end — before it asks the account service to mint, and MUST receive the key only in a delivery request signed by the account service's transfer signer to its fixed endpoint, never in an answer and never at a caller-supplied address. It MUST seal a delivery only while the attempt is `awaiting`, every member of the binding equals its record, and the approval and the window hold. It MUST NOT send another mint request for a connection whose attempt is not proven to have issued nothing. A paid start MUST be refused `payments_not_issuable` unless the consent, the paid grant and the readiness answer, with its clock-evidence source and a signer clock bound whose period has not ended, are all configured, and an introductions connection MUST depend on none of the paid grant, readiness or Payments.

#### Scenario: The key is delivered

- **WHEN** the account service delivers the key for an `awaiting` attempt while the approval and the window hold, and every binding equals the service's record
- **THEN** the service seals the secret and moves the attempt to `sealed` in one transaction, and answers a receipt without a secret

#### Scenario: A delivery is repeated exactly

- **WHEN** the same delivery request is repeated exactly
- **THEN** the service answers the same receipt, seals nothing again, and no second key exists

#### Scenario: A delivery is late

- **WHEN** a delivery arrives at or after the approval's or the window's end, or after the attempt is `fenced` or `withdrawn`
- **THEN** the service refuses it `409 delivery_fenced`, keeps no copy of its secret, and an attempt still `awaiting` is `fenced` in the same transaction

#### Scenario: A delivery's binding differs

- **WHEN** a delivery names a connection, approval, key id, permission digest, payee, storefront principal, client-key digest or window that is not the recorded one
- **THEN** the service refuses it `409 delivery_mismatch`, seals nothing, keeps no copy of its secret, and leaves the attempt as it was

#### Scenario: A sealed attempt is delivered again under a new request

- **WHEN** a delivery under a new request id names an attempt already `sealed` or `acknowledged`
- **THEN** the service refuses it `409 delivery_concluded` and seals nothing

#### Scenario: The delivery's acknowledgement is lost

- **WHEN** the service sealed a delivery and its receipt did not reach the account service
- **THEN** the account service's authoritative key state and the service's custody state agree on the key's id, nothing is minted again, and nothing is revoked

#### Scenario: The delivery is lost

- **WHEN** the account service reports a key minted for an attempt whose delivery the service never sealed
- **THEN** the attempt is `fenced` by the account service's fence or at the window's end, the connection ends once the account service confirms the exact key revoked, and another key needs a new start and approval

#### Scenario: The sealed copy is destroyed

- **WHEN** the first acknowledgement destroys the sealed copy of a delivered key
- **THEN** the attempt is `acknowledged`, the key stays live, and no deletion of a receipt or status record revokes it

#### Scenario: The sealed copy is destroyed on a failure

- **WHEN** a lapse, an expiry or a disconnect destroys the sealed copy
- **THEN** the attempt is `withdrawn` and the key is revoked by exact id, counted only on the account service's confirmation

#### Scenario: A paid start without readiness configured

- **WHEN** a paid start arrives and the readiness answer is not configured
- **THEN** the service refuses it `payments_not_issuable`, and an introductions start is still accepted

#### Scenario: An introductions connection redeems

- **WHEN** an `introductions` connection is redeemed
- **THEN** it receives only its registry write keys

### Requirement: The custody state, the mint request and the delivery principal are decided and read

The service MUST answer an attempt's custody status to the transfer signer it pins alone, as a `RERUN` read without a secret: the attempt, the connection, the approval, the key's id once learned, the payee, the permission digest, the storefront's complete principal and client-key digest, the window's start and end, the state (`awaiting`, `sealed`, `fenced`, `acknowledged` or `withdrawn`) and, exactly when `acknowledged`, the first acknowledgement's kind and instant. The key's id MUST be stated in `sealed`, `acknowledged` and `withdrawn`. A delivery's receipt and a fence's answer MUST be that same form. A read MUST change nothing. The service MUST admit a delivery, a fence and a status read only from that signer as the role `connection-delivery`, a key distinct from the consent signer and from the login issuer keys. It MUST repeat a lost mint request under the same attempt id and take the attempt's state as the answer, and mint nothing new after an uncertain outcome. Where it holds no key id for an attempt, it MUST take the one in the first delivery or fence that is authenticated as the pinned transfer signer in its role and audience and whose every other member equals its record for that connection and attempt, MUST record it once, and MUST refuse a later message naming another with `409 delivery_mismatch`; a later mint or key-state answer naming another MUST be taken as evidence of nothing, and a refused message MUST establish no id. Taking an id MUST move no deadline and mint nothing. It MUST relay only a verification URI equal to the `/connect` page the signed seller-services document names, and MUST refuse a consent answer naming another with a signed `503 storefront_connection_unavailable`, issuing nothing.

#### Scenario: The custody state is read

- **WHEN** the delivery principal reads an attempt's custody state
- **THEN** the service answers the attempt's whole binding and one of the five states, signed and without a secret, changes nothing, and answers no other caller

#### Scenario: A lost mint request is repeated

- **WHEN** a mint request is lost and repeated under the same attempt id
- **THEN** the attempt's state answers it, and no second mint is requested

#### Scenario: A delivery comes from another signer or role

- **WHEN** a delivery is signed by a key other than the pinned delivery principal, or under another role
- **THEN** the service refuses it, seals nothing and keeps no copy of its secret

#### Scenario: A consent answer names another verification page

- **WHEN** the account service's consent answer names a verification URI other than the document's `/connect`
- **THEN** the service answers a signed `503 storefront_connection_unavailable` and issues nothing

#### Scenario: The delivery overtakes the mint answer

- **WHEN** an authenticated delivery, exact in every other member, arrives for an attempt with no key id yet
- **THEN** the service records its key id and seals it, without asking the account service first

#### Scenario: A later message names another key id

- **WHEN** a delivery, fence or mint answer names a key id other than the one recorded for the attempt
- **THEN** the recorded id and the attempt stay as they were, and a delivery or fence is refused `409 delivery_mismatch`

#### Scenario: A first delivery attempt crashed

- **WHEN** an exact repeat of a delivery is answered `exact_retry_outcome_unknown` and the custody state is `awaiting` within the window
- **THEN** the same payload is accepted under a new request id and the same attempt, and sealed once, and when the custody state is `sealed` no second copy is sealed

### Requirement: One attempt can be fenced, exactly and once

The service MUST let the transfer signer fence one exact attempt by a request naming its whole binding. In one conditional write the attempt MUST move from `awaiting` to `fenced`; in any other state nothing MUST change; and the answer MUST be the attempt's current status. A fence and a delivery MUST contend for the same record so that exactly one takes effect, and a `fenced` attempt MUST never be sealed. A repeated fence MUST change nothing. A fence whose binding differs MUST be refused `409 delivery_mismatch`, and one naming an unknown attempt `404 attempt_not_found`, each changing nothing. A fence MUST NOT mint, read a secret, or change another attempt, a key or a connection. `fenced`, `acknowledged` and `withdrawn` MUST be terminal.

#### Scenario: A fence comes before the delivery

- **WHEN** an `awaiting` attempt is fenced and its delivery arrives afterwards
- **THEN** the fence answers `fenced`, the delivery is refused `409 delivery_fenced`, and no copy of its secret is kept

#### Scenario: The delivery comes before the fence

- **WHEN** a delivery is sealed and a fence for the same attempt arrives afterwards
- **THEN** the fence answers `sealed` and changes nothing

#### Scenario: A fence and a delivery race

- **WHEN** a fence and a delivery for one `awaiting` attempt are processed at once
- **THEN** exactly one takes effect, and the other is answered from the state it left

#### Scenario: A fence is repeated later

- **WHEN** a fence is repeated after the attempt was acknowledged
- **THEN** the service answers `acknowledged` and changes nothing

#### Scenario: A fence names another binding

- **WHEN** a fence names a recorded attempt with another connection, approval, key id, recipient or window
- **THEN** the service refuses it `409 delivery_mismatch` and the attempt is unchanged

### Requirement: Payout status fails closed on anything but a verified ready answer

For a current `paid` connection, `payout-status` MUST answer from Arkhai payments' signed read-only readiness answer for the connection's payee, relayed verbatim by the account service and verified under the Payments signer the service pins, never on the account service's signature alone, with a `valid_until` no later than Payments' own, and MUST use an answer only as "A readiness answer is used only while clock evidence proves it current" admits. Only Payments' own signed state MUST be relayed as a state. An answer it cannot verify, a stale one, one not proven current, an unreachable Payments, the account service's `payout_readiness_unavailable` or no readiness publication MUST be answered with a signed `503 storefront_connection_unavailable`, never as a state. An `introductions` connection MUST be refused `409 payout_status_not_applicable`. The service MUST NOT record or cache a payout answer, the ordering instant below apart, MUST hold no readiness credential, and MUST answer payout status from readiness alone, whatever the paid grant's configuration has since become.

#### Scenario: Payments cannot be reached

- **WHEN** a paid connection asks its payout status and Payments does not answer
- **THEN** the service answers a signed `503 storefront_connection_unavailable`, never `ready` and never a state

#### Scenario: The account service cannot relay readiness

- **WHEN** the account service answers `payout_readiness_unavailable`
- **THEN** the service answers a signed `503 storefront_connection_unavailable`, never a state

#### Scenario: The relay is signed and its content is not

- **WHEN** the account service's answer verifies and the readiness answer inside it does not verify under the pinned Payments signer, or names another payee
- **THEN** the service answers a signed `503 storefront_connection_unavailable`, never a state

#### Scenario: The paid grant is no longer configured

- **WHEN** a delivered paid connection asks its payout status after the paid grant's configuration was withdrawn
- **THEN** it is answered from Payments' signed readiness as before

#### Scenario: Payments' answer is stale

- **WHEN** Payments' signed answer is past its `validUntil`
- **THEN** the service refuses it and never extends its validity

### Requirement: A readiness answer is used only while clock evidence proves it current

At each verification of Payments' answer the service MUST take the present instant from its process's time source alone and obtain, from its clock-evidence port, error widths for that same reading, and MUST derive from them the interval `[earliest, latest]` in which the instant lies. The evidence MUST be metadata about the installed source and MUST NOT supply an instant taken as the present one. The widths MUST include what the source's whole-second reading drops, and drift over the sample's age, time suspended included; they MUST be used only where evidence read before and after the reading names one sample generation and states qualified coverage that holds, and MUST NOT be used beyond that coverage. No instant may be carried over or extrapolated. It MUST hold a configured bound `P` on the error, in either direction, of the signed `readAt` against UTC at the moment it was captured, which bounds the fixed signed pair for its whole lifetime, taken from a reviewed qualification resting on evidence independent of the signer, whose period covers that lifetime; `P` MUST have no default, and the service MUST NOT ask the signer for its clock. An answer whose `readAt` is after `latest + P` contradicts the bound and MUST be refused at once, with no wait. It MUST use the answer only while `earliest - P` is at or after `readAt` and `latest + P` is before `validUntil`, equality there refused, comparing the exact signed values with no rounding and no leeway. Evidence that is missing, stale, unsynchronized, outside its coverage, of another generation, disrupted by a clock step or suspension, or contradictory, an injected source or a mix of real and injected parts in production, and a `P` that is absent or whose period does not cover the lifetime, MUST be answered with a signed `503 storefront_connection_unavailable`. A single offset measurement MUST NOT stand for either the source of the widths or `P`. Such a refusal MUST NOT end a connection or revoke a key, and an introductions connection MUST depend on none of this evidence.

A negative answer is one whose Payments signature verifies, over `readAt` and `validUntil`, for exactly the connection's payee and environment and which states anything but `ready`; an error without valid signed endpoints is no answer, MUST fail its request and MUST NOT be recorded as one. For each payee and environment the service MUST durably keep, from negative answers, an upper bound on their captures, a mark that one is unjudged, the greatest `readAt`, and the qualification that last certified the upper bound. It MUST record a negative answer before it answers that request, with or without clock evidence, one judged to contradict the bound excepted. It MUST treat a negative as covered, and raise the upper bound to at least its `readAt + P`, only where on widths taken after its receipt the qualification's period holds from its `readAt` through `latest`, and MUST otherwise mark it unjudged. A record a covered negative creates MUST take that qualification as certifying, and a later recording MUST NOT change an existing record's certification. The upper bound and the greatest `readAt` MUST NOT fall, and no recorded negative may be discarded or reset. It MUST use a `ready` answer only where no record stands, or the record is unmarked, was certified by the configured qualification and the ready `readAt` less `P` is after the upper bound, judged after any wait; otherwise it MUST answer `503 storefront_connection_unavailable`.

A marked record, or one certified by another qualification, MUST be certified only in the final judgement of a `ready` answer: the service MUST read the record, only then take a fresh reading and widths, raise the upper bound to at least that `latest` and the greatest `readAt + P`, clear the mark and record the configured qualification, and MUST write this only where no negative was recorded since the read, reading and sampling again otherwise. Without widths and a composed qualification it MUST change nothing. A qualification is its evidence, the environment's activation record and its bound together: a change to any, a correction or a replacement after a withdrawal, is another qualification.

The service MUST take `P` only from a configured activation record for its environment, and MUST treat the record as absent unless its environment, signing service identity, contract version and digests are those the deployment pins and its `P` equals the bound of the pinned reviewed publication; a record MUST NOT override or widen that publication. Without such a record the service MUST NOT compose paid readiness. After a withdrawal, paid readiness MUST be composed again only with a replacement record resting on fresh evidence, after an independent review of that activation and its qualification and, separately, a renewed review of the local clock evidence.

Where the comparison with `readAt` alone fails on a non-contradictory answer, the service MAY wait on that same answer within the same request, for no longer than that comparison needs, under one deadline fixed when the request arrived that leaves time to verify, sign and return, and MUST NOT begin a wait that would pass the deadline or leave no instant before `validUntil`. After a wait it MUST obtain a fresh reading and widths and judge every condition again, that the connection is still current included, before it uses the answer. It MUST NOT cache, record, share or reuse the answer beyond that request, hold a lock or database transaction while it waits, or change `readAt` or `validUntil`. The evidence and the bound MUST NOT appear on the wire. A test double of the port MUST supply its widths for the installed source's reading and MUST be refused outside tests. The service MUST compose paid readiness, and so accept a paid start, only with its own clock-evidence adapter qualified for its process and deployments and a reviewed `P`, under a reviewed publication that refuses any incompatible form, fixes a `ready` answer's `readAt` before its evidence read and any other answer's after its last evidence read, signs every verdict with both endpoints rounded down, `P` covering that rounding, states the bound, and requires an activation record for each environment, owned by the signing service's operator and withdrawn before a change that affects the evidence or a rollback, the change waiting for every holder's confirmation that its paid readiness is closed.

#### Scenario: The answer contradicts the bound

- **WHEN** a verified answer's `readAt` is after `latest + P`
- **THEN** the service waits for nothing and answers `503 storefront_connection_unavailable`

#### Scenario: An older ready answer follows a negative one

- **WHEN** a verified answer stating anything but `ready` has been seen, and a `ready` answer not proven captured later is judged, in the same or another request
- **THEN** the service does not use the `ready` answer and answers `503 storefront_connection_unavailable`

#### Scenario: A negative answer arrives without clock evidence

- **WHEN** a verified negative answer arrives while the port gives no widths or no `P` covers it
- **THEN** the service records it before answering, and uses no `ready` answer the kept values do not admit

#### Scenario: An unjudged negative is certified

- **WHEN** a marked record meets the final judgement of a `ready` answer while widths and a composed qualification exist
- **THEN** the service raises the upper bound to at least a `latest` sampled after reading the record, clears the mark and answers `503 storefront_connection_unavailable`, and a later `ready` whose `readAt` less `P` is after that bound can be used

#### Scenario: A negative arrives during certification

- **WHEN** a negative answer is recorded after the record was read and before the certification is written
- **THEN** the certification is not written from that sample and the negative is not lost

#### Scenario: A qualification is replaced

- **WHEN** a record was certified by a qualification other than the configured one
- **THEN** no `ready` answer is used until the record is certified afresh, and its upper bound does not fall

#### Scenario: The activation record does not match

- **WHEN** the configured record's environment, signing service identity, contract version or digests differ from the deployment's pins, or its `P` differs from the pinned publication's bound in either direction
- **THEN** the service treats it as absent: a paid start is refused `payments_not_issuable` and payout status is answered `503 storefront_connection_unavailable`

#### Scenario: The record is removed

- **WHEN** a delivered paid connection asks its payout status of a service whose activation record was removed
- **THEN** the service answers `503 storefront_connection_unavailable` and ends no connection

#### Scenario: An error carries no signed endpoints

- **WHEN** Payments' reply is an error without valid signed `readAt` and `validUntil`
- **THEN** the service answers `503 storefront_connection_unavailable` and records no negative

#### Scenario: A bound is corrected

- **WHEN** a reviewed correction states a smaller bound than the one a negative answer was recorded under
- **THEN** the kept upper bound does not fall

#### Scenario: The time source is injected

- **WHEN** the production clock-evidence adapter is composed over an injected time source
- **THEN** it gives no widths, payout status is answered `503 storefront_connection_unavailable`, and the service still starts

#### Scenario: No clock evidence is qualified

- **WHEN** the service has no qualified clock-evidence adapter
- **THEN** a paid start is refused `payments_not_issuable` and an introductions start is accepted

#### Scenario: The answer is proven current

- **WHEN** `earliest - P` equals `readAt` and `latest + P` is before `validUntil`, with every other condition holding
- **THEN** the service answers Payments' state with the signed `read_at` and a `valid_until` no later than Payments' own

#### Scenario: The answer may have reached its end

- **WHEN** `latest + P` equals `validUntil`
- **THEN** the service answers `503 storefront_connection_unavailable`

#### Scenario: A fresh answer arrives too fast to be proven

- **WHEN** a verified answer fails only the comparison with `readAt`, and the wait it needs fits the request's deadline and the answer's validity
- **THEN** the service waits, takes a fresh interval, judges every condition again and answers from that same answer, its instants unchanged

#### Scenario: The wait does not fit

- **WHEN** the wait would pass the request's deadline or leave no instant before `validUntil`
- **THEN** the service begins no wait and answers `503 storefront_connection_unavailable`

#### Scenario: The evidence is lost during a wait

- **WHEN** the interval taken after a wait is missing, stale or contradicts the earlier one, or the connection has begun to end
- **THEN** the service does not use the answer

#### Scenario: Another request follows

- **WHEN** a second payout request arrives while an answer is awaited or after it was used
- **THEN** the service asks the account service again, and uses the first answer for the first request alone

#### Scenario: The signer's bound does not cover the answer

- **WHEN** `P` is not configured, or its period ends before the answer's `validUntil`
- **THEN** payout status is answered `503 storefront_connection_unavailable`, the connection keeps its keys, and an introductions start is still accepted

### Requirement: Installation, replacement and disconnect follow the consumed contract

An acknowledgement MUST name exactly the delivered credentials, each `installed` or `verified`, and its first move MUST destroy the sealed set in the same transaction. Without a first acknowledgement before 600 seconds after the window's start the service MUST revoke every delivered key and end the connection `install_unconfirmed`; that deadline MUST govern the first acknowledgement alone, a later acknowledgement moving `installed` to `verified` MUST need no secret and MUST have no deadline here, and the service MUST verify the acknowledgement's two bound proofs, the storefront principal's signature and the connection's client key's, and record the storefront's attestation as its claim, never as the service's own observation of a running storefront, and an acknowledgement naming what the connection already is MUST move nothing. A replacement MUST need its own fresh, explicit approval, MUST bind only to a current connection of the consenting account that no other replacement holds, and MUST retire it only on its own `verified` acknowledgement, its running verification apart from `installed`, once the account service has recorded it; the prior connection MUST stay active until then. A replacement's binding MUST be released only on authoritative terminal evidence that it will not be `verified`: denied, expired, `install_unconfirmed`, disconnected, withdrawn or replaced, each once its own revocations are confirmed; while it is `installed`, `revoking` or `issuance_uncertain`, or has a `verified` report unanswered, the binding MUST stand, a disconnect freeing it only once its revocations are confirmed and no such report is outstanding, and a failed replacement MUST NOT revoke the prior connection. A disconnect MUST answer `revoking` until every issuer confirms, then `disconnected`; a revocation MUST count only on its issuer's confirmation.

#### Scenario: No acknowledgement arrives

- **WHEN** 600 seconds pass after the window's start with no acknowledgement
- **THEN** the sealed set is destroyed, every delivered key is revoked by exact id, and the connection ends `install_unconfirmed` once each issuer confirms

#### Scenario: An installed connection is later verified

- **WHEN** a connection acknowledged `installed` is later acknowledged `verified` by the storefront
- **THEN** it moves to `verified`, no sealed copy is involved, and no deadline of the window applies

#### Scenario: A replacement verifies

- **WHEN** a replacement's acknowledgement states every credential `verified` and the account service answers that it recorded it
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

The set MUST be sealed under `keyset-aead` from its first mint, or the sealing of a delivered secret, only until the first acknowledgement that moves the connection, a disconnect, or the window's lapse, and every copy MUST be destroyed then, recording a destruction on that acknowledgement as `acknowledged` and any other as `withdrawn`; an attempt never sealed ends `fenced`. Outside the window the service MUST NOT keep a copy of an issued secret.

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

The service MUST carry a versioned `storefront-connection.v1` schema, covering its six storefront routes and its three delivery routes, with synthetic examples and refusal vectors under its `contract_data/`, MUST declare the version it serves, and its tests MUST replay every vector against the served service and fail when a served form differs from the committed one. Each prerequisite MUST be consumed only through its producer's reviewed publication, vendored with its revision and digest.

#### Scenario: A served form drifts

- **WHEN** a route's served answer differs from the committed schema
- **THEN** the producer's contract test fails

### Requirement: Each route declares its exact-retry resolution and holds no secret for replay

The service MUST declare each route as `marketplace-identity` requires: the start, the poll and the payout status `RERUN`, and the acknowledgement, the checks, the disconnect and the account service's delivery `RECORDED`, and the delivery's status read and the fence `RERUN`; a delivery's secret MUST NOT be recorded for replay and its replay state MUST hold the request's hash alone. The poll MUST answer a re-run from the connection's sealed set, a domain record, and MUST NOT record a response carrying a secret for replay. A start's exact repeat by the same principal under the same request id and body, while that connection is pending, MUST be answered with the same connection and a fresh device code that invalidates the earlier one, the user code and verification URI unchanged, only once the account service has answered the repeated consent request, without restarting or extending any deadline, restoring any permission, recording the device code for replay, storing or logging the user code, or touching an approval, a grant issued or a `verified` connection; once the start is no longer pending, the repeat MUST be answered as applied, without a device code. An exact retry of a `RECORDED` route past retention MUST be answered `410 exact_retry_expired`, and an acknowledgement or disconnect sent anew whose body names what the connection already is MUST be answered, signed and without a secret, with the recorded state. A client that receives a recorded answer past its `validUntil` MUST be able to read the current state the same way. The connection rows and the issuers' attempt identities MUST be kept as domain records apart from the bounded replay state.

#### Scenario: A lost acknowledgement is resumed past retention

- **WHEN** a storefront repeats an acknowledgement exactly after the retention has passed
- **THEN** the service answers `410 exact_retry_expired`, and the same body sent anew is answered with the connection's recorded state and no secret

#### Scenario: A pending start is repeated

- **WHEN** a storefront repeats its start exactly while the connection is pending
- **THEN** the service answers the same connection with a fresh device code, the earlier code is invalid, the user code, verification URI and deadlines are the first start's, `expiresIn` is the seconds then remaining, and no second connection exists

#### Scenario: A pending start is repeated while the account service is silent

- **WHEN** a storefront repeats its start exactly and the account service does not answer
- **THEN** the service answers `503 storefront_connection_unavailable` and the earlier device code still works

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

The service MUST take the consent's expiry and `interval` from the account service's consent answer, answering `expiresIn` as the whole seconds remaining, and MUST issue the device code itself, keeping only its hash. It MUST ask the account service for the consent's state, one signed read carrying the approval's state and the standing record's, on each storefront poll and on its recovery duty's interval. It MUST deliver only while the approval holds at the first successful poll. A standing record `revoking` or `ended` MUST end a connection still live here, `replaced` where its cause is `replaced`, `expired` where its cause is `failed` or `lapsed` and the set was not delivered, and `disconnected` otherwise; a connection already ending here MUST keep the end it recorded, whatever cause the standing record states. Either way every key MUST be revoked by exact id and counted only on its issuer's confirmation. An approval that expired after delivery MUST end nothing. An account service that does not answer, answers `slow_down`, or whose answer does not verify, MUST be taken to have said nothing: the last verified state MUST stand, delivery and issuance MUST wait for a fresh verified state, and silence MUST NOT revoke or grant anything.

#### Scenario: The account service does not answer

- **WHEN** the consent-state read gets no answer for a verified connection
- **THEN** the connection stays as it was, nothing is revoked or issued, and delivery waits for a verified answer

#### Scenario: The standing record is withdrawn after verification

- **WHEN** the account service reports a verified connection's standing record `revoking` or `ended`
- **THEN** the connection moves to `revoking` and then, once every issuer confirms, `replaced` where the cause is `replaced` and `disconnected` otherwise

#### Scenario: The account service records a failure before delivery

- **WHEN** the standing record of a live connection whose set was not delivered reads `revoking` with the cause `failed`
- **THEN** the connection ends `expired` once every issuer confirms, never `disconnected`

#### Scenario: The standing record names another cause than the service's own end

- **WHEN** the service ended a connection for the storefront's disconnect and the standing record reads the cause `failed`
- **THEN** the connection ends `disconnected`, and neither record is changed to match the other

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

### Requirement: Acknowledgements and ends are reported to the account service until it answers

The service MUST report each recorded acknowledgement to the account service, for paid and introductions connections alike, and MUST send each failure, lapse, expiry and disconnect of a connection that has a standing record as a withdrawal with its cause, `lapsed` for a window passed without a first acknowledgement, `disconnected` for the storefront's disconnect and `failed` otherwise, MUST send nothing for a start never approved, writing each in the transaction that records the acknowledgement or the end, keeping it durably and repeating it, with backoff, until it has a signed, final answer, and taking a signed standing record as the withdrawal's final answer whatever cause it names. It MUST count a start as never approved only on a verified state read showing no standing record with the approval `denied` or `expired`, or on a signed `connection_not_found` to a state read where it has never held any answer showing that the account service holds the connection and the read was made after its one consent request can no longer commit, 600 seconds after that request's origin, later by the configured clock tolerance; until then it MUST keep reading, and MUST withdraw as `failed` a standing record that appears. `connection_not_found` MUST NOT negate a known standing record, mint or unresolved attempt. A report's answer MUST NOT be taken to confirm a revocation, close an attempt or discharge a cleanup. It MUST answer the storefront's acknowledgement when it records it, without waiting for the report. It MUST retire a replaced connection only on positive, authenticated evidence: the signed answer for its replacement stating `verified` recorded, whatever that answer's standing, or the replaced connection's own verified state showing its standing record ending with the cause `replaced`. Either MUST retire it once and end it `replaced`. While a `verified` report is unanswered the replacement's binding MUST stand. Where the withdrawal of the replacement was ordered first, the replacement MUST end, its binding MUST be released once its revocations are confirmed, and the replaced connection MUST keep its keys. While the account service is silent the replaced connection MUST keep working and nothing MUST be ended by the silence.

#### Scenario: The report is not answered

- **WHEN** a replacement is acknowledged `verified` and the account service does not answer the report
- **THEN** the storefront's acknowledgement is answered, both connections keep their keys, and the report is repeated until answered

#### Scenario: A withdrawal was ordered before the report

- **WHEN** the account service answers a replacement's `verified` report with no `verified` recorded and its standing record ending
- **THEN** the replacement is revoked, and the replaced connection keeps its keys and its state

#### Scenario: The report's answer is lost and the replacement is then withdrawn

- **WHEN** the repeated `verified` report is answered `recorded` `verified` with the replacement's standing record ending
- **THEN** the replaced connection is retired once and ends `replaced`, and the replacement ends for its own cause

#### Scenario: The replaced connection's standing says replaced

- **WHEN** the replaced connection's verified state shows its standing record ending with the cause `replaced` before the report is answered
- **THEN** it is retired once and ends `replaced`

#### Scenario: A connection is not found too early or after it was known

- **WHEN** a state read answers `connection_not_found` before the consent request can no longer commit, or for a connection the account service had answered about
- **THEN** the service takes it as silence and ends no obligation

#### Scenario: A start never approved ends

- **WHEN** a pending start is denied or expires
- **THEN** no withdrawal is sent

#### Scenario: An introductions replacement verifies

- **WHEN** an introductions replacement is acknowledged `verified` and the account service records it
- **THEN** the replaced connection is retired in the same way as a paid one

### Requirement: Switched off, the service begins nothing and still ends what it holds

An operator's one setting MUST switch the service off. Off, it MUST refuse a start, a poll, a repeated redemption included, and the checks with a signed `503 storefront_connection_unavailable`; MUST send no consent request and no mint request; MUST refuse a delivery and fence its attempt; and MUST NOT read, transfer or deliver a sealed secret or extend a deadline. It MUST keep serving, for the connections it holds, the acknowledgement, the disconnect, the payout status, the custody-status read and the fence, and MUST keep its recovery duty running: the lapse, the reports, the withdrawals, the revocations and the state reads. It MUST keep serving its configured seller-services document unchanged.

#### Scenario: A redemption is repeated while off

- **WHEN** a storefront repeats its redeeming poll while the service is switched off
- **THEN** it is refused `503 storefront_connection_unavailable`, and no sealed secret is read

#### Scenario: An undelivered set while off

- **WHEN** the window ends on a set that was never redeemed while the service is switched off
- **THEN** the sealed set is destroyed and every key is revoked by exact id

#### Scenario: A disconnect while off

- **WHEN** a storefront disconnects while the service is switched off
- **THEN** the disconnect is recorded, and every key is revoked and confirmed as when it is on

### Requirement: Each signer is pinned for its one use

The service MUST pin the account service's consent signer, its transfer signer and Arkhai payments' readiness signer by configuration, each for its one use, with the account service's one endpoint and trust anchor, and each issuable registry's name, origin, authority and principal. It MUST refuse to start when two of the three signer principals, or one of them and its own, are the same key, or a registry's entry is incomplete or repeats a name. It MUST compare identities whole, and MUST NOT carry or compare a fingerprint in a message.

#### Scenario: One key is pinned for two uses

- **WHEN** the configuration pins the consent signer and the transfer signer as the same key
- **THEN** the service refuses to start, naming both settings

#### Scenario: A delivery binds another key with the same fingerprint

- **WHEN** a delivery names a client-key digest that differs from the recorded one
- **THEN** it is refused `409 delivery_mismatch`, whatever fingerprint either would show
