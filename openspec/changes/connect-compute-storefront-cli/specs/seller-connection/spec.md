## ADDED Requirements

### Requirement: The connection service is found from a configured, signed document

A seller CLI MUST find the marketplace's storefront connection service only from the
`arkhai.seller-services.v1` document its `[StorefrontConnection] service_document` names,
and MUST accept that document only when its signature verifies under one of the configured
`directory_principals`, it is within its validity, and its environment is the configured
`environment`. It MUST take the service's origin, verification URI and principals from the
document's `storefront-connection` entry, MUST ignore services it does not know, and MUST
NOT take any of them from a registry. No packaged default MUST name a document or a
principal.

#### Scenario: A valid document

- **WHEN** the configured document is signed by a configured directory principal, within its validity, and names the configured environment
- **THEN** the CLI uses its connection service's origin, verification URI and principals

#### Scenario: A document for another environment

- **WHEN** a validly signed document names `dev` and the configuration expects `prod`
- **THEN** the CLI refuses it, naming both environments, and contacts no connection service

#### Scenario: A document signed by another principal

- **WHEN** the document's signer is not a configured directory principal
- **THEN** the CLI refuses it and contacts no connection service

### Requirement: A connection starts signed by the storefront's principal with a fresh client key

`connect` MUST generate a fresh Ed25519 client key for the connection, exclusively, as an
owner-only credential, and MUST sign the start with the storefront's principal under the
version 3 profile as `Market-Role: seller`, addressed to the service's principal, naming the
client key, the storefront's name and base URL, the registries it asks for by their
configured authority names, the case and any connection it replaces. It MUST verify every
answer under the version 3 response profile against the service's principals and refuse an
answer past its `validUntil`. It MUST show the user code and the verification URI and MUST
NOT print the device code, the client key or a proof.

#### Scenario: A seller starts a connection

- **WHEN** a seller runs `connect` for a storefront configured with one registry and the case `introductions`
- **THEN** the CLI prints the user code and the verification URI, keeps the client key owner-only, and records the connection's state

#### Scenario: An answer signed by another principal

- **WHEN** an answer to the start is signed by a principal the document does not list
- **THEN** the CLI refuses it, records nothing as started, and installs nothing

### Requirement: The provider's wire is held to its published fixture

The connection service's client MUST be held to the provider's published schema and test
vectors, vendored under the client kit's `contract_data/`, and no SCM test or diagnostic
MUST frame or sign a connection-service message other than through those vectors.

#### Scenario: The vendored vectors change

- **WHEN** a vendored vector of a signed redeem answer differs from what the client accepts
- **THEN** the client's contract test fails

### Requirement: Issued credentials are installed into the existing secret overlay only

`connect` MUST install the redeemed credentials only into the secret overlay
`--secrets-file` names, merging only the values the connection owns — each registry's
`[registry.auth]` entry, `[Settlement.arkhai_payments].api_key`, the matching
`[[DisputeCredential]]`'s `api_key`, and `[StorefrontConnection.installed]`'s `connection`
and `case`, which hold no secret and no service origin or principal —
preserving every other value and comment, writing at mode 0600 through an atomic
replacement that refuses a changed original. It MUST create a missing overlay
exclusively, MUST keep each operation's exact backup as `<overlay>.<connection>.bak` at mode
0600 until the operation ends, and MUST refuse a new operation while another connection's
backup exists, naming it. It MUST refuse a target it cannot write. No secret value MUST
appear in its output, its state record or a log.

Whenever it rolls an operation back — a failed verification, a failed replacement, or a
lapse past the provider's window — the CLI MUST first compare the overlay with the digest
of the bytes the operation wrote, which its state record keeps with whether the operation
created the file. When they match, it MUST restore the operation's backup through the same
atomic replacement, or remove the file the operation created through a guarded removal: it
MUST move the file atomically to a private name in the same directory, compare the moved
bytes with the digest again, delete them only when they match, and otherwise put them back
at the overlay's path without replacing any file there, keeping the private copy when the
path is taken, and report the conflict as below. When they differ, it MUST NOT
roll anything back: it MUST keep the backup, report a conflict naming the overlay, the
backup and the connection's values, exit non-zero, and leave the operation in its phase.

#### Scenario: The first installation

- **WHEN** a seller redeems a connection and the named overlay does not exist
- **THEN** the CLI creates it at mode 0600 holding only the connection's values, with no backup

#### Scenario: An existing overlay

- **WHEN** the overlay holds a wallet key and comments
- **THEN** after installation it still holds them unchanged beside the connection's values, and the connection's backup holds the original bytes

#### Scenario: A read-only target

- **WHEN** `--secrets-file` names a file the CLI cannot write
- **THEN** the CLI refuses before redeeming, naming the file, and nothing is issued

#### Scenario: Another operation's backup remains

- **WHEN** a backup left by another connection's operation exists beside the overlay
- **THEN** the CLI refuses the new operation, naming that backup, and changes nothing

#### Scenario: A rollback after the seller edited the overlay

- **WHEN** a connection's verification fails after the seller has edited the overlay since the CLI installed into it
- **THEN** the CLI leaves the overlay as the seller left it, keeps the operation's backup, and reports a conflict naming both files

#### Scenario: A rollback of a first installation

- **WHEN** the verification of a connection whose installation created the overlay fails, and the overlay is as the CLI wrote it
- **THEN** the CLI removes the overlay and keeps no backup

#### Scenario: The seller edits a created overlay while its rollback removes it

- **WHEN** the seller's edit lands in a created overlay after the CLI compared it with the written digest and before the CLI removed it
- **THEN** the CLI deletes nothing the seller wrote: the edited file is back at the overlay's path, or kept beside it under its private name when a new file has taken the path, and the CLI reports a conflict and leaves the operation in its phase

### Requirement: A manually owned value is never overwritten silently

`connect` MUST refuse to overwrite a credential the overlay holds that no connection
installed, naming the setting and never its value, unless the seller passes
`--replace-manual`, when the old value MUST be kept in the operation's backup. A storefront
configured without a connection MUST work as before.

#### Scenario: A manually installed registry key

- **WHEN** the overlay holds a registry key the seller set by hand and a connection issues one for the same registry
- **THEN** the CLI refuses without `--replace-manual`, naming `[registry.auth]` and the registry, and the overlay is unchanged

### Requirement: The Payments and Mediation credential is installed only against signed origins

A `paid` connection's Payments credential MUST be installed only where the configured
Payments `service_url` and the configured `[[Dispute]]` authority's origin are the origins
the signed seller-services document's `payments` entry names. A configured origin other than
the signed one MUST be refused, naming both. While the document names no `payments` entry,
a `paid` connect MUST be refused before it starts, naming the missing entry; an
`introductions` connect MUST go ahead.

#### Scenario: The signed entry is absent

- **WHEN** a seller runs `connect` for the case `paid` and the document has no `payments` entry
- **THEN** the CLI refuses before starting, naming the missing entry

#### Scenario: A configured origin differs from the signed one

- **WHEN** the configured Payments `service_url` is not the signed Payments origin
- **THEN** the CLI installs no Payments credential, names both origins, and acknowledges nothing

### Requirement: The acknowledgement is installed in the window and verified once the storefront runs on the keys

After installing and checking every credential from the written overlay, `connect` MUST
acknowledge each one `installed`, signed by the principal and proven by the client key,
within the provider's redemption window, and MUST NOT acknowledge `verified` then.
`connect verify` MUST acknowledge `verified` only when the running storefront's signed
system status reports the connection it loaded as this connection and every credential's
check passes. The storefront's signed system status MUST report the connection id from
`[StorefrontConnection.installed]`, which is no secret.

#### Scenario: Installation is acknowledged

- **WHEN** every installed credential checks from the written overlay
- **THEN** the CLI acknowledges each `installed` within the window and none `verified`

#### Scenario: The storefront has not restarted

- **WHEN** a seller runs `connect verify` while the running storefront's status reports the previous connection
- **THEN** the CLI acknowledges nothing and says the storefront has not loaded the connection

#### Scenario: The storefront runs on the new keys

- **WHEN** the running storefront's status reports this connection and every check passes
- **THEN** the CLI acknowledges every credential `verified`

### Requirement: An interrupted connection resumes from its state record

Each operation MUST keep an owner-only state record beside the overlay holding the
connection's id, service origin, environment, case, registries, any replaced connection, its
phase, and the request in flight, and no issued secret. Before it sends any request, the CLI
MUST write the operation, its request id and its canonical body to the record atomically, and
MUST advance the phase only once the reply is handled. `connect --resume` MUST continue the
operation from its phase, sending a request in flight again only as an exact retry of the
recorded request, and MUST NOT redeem a connection twice. A record left before the start was
answered MUST resume as a new connection. Past the provider's redemption window, `--resume`
MUST send nothing more, MUST roll the overlay back as the installation requirement allows if
it was written, and MUST report the connection lapsed. A lapsed or uncertain operation MUST keep its original
case. The client key and the start's device code MUST be kept owner-only until the
`verified` acknowledgement or the connection's end, and deleted then.

#### Scenario: The redeem reply is lost

- **WHEN** the redeem's reply is lost and the seller runs `connect --resume` within the window
- **THEN** the CLI sends the recorded redeem again with the same request id and body, receives the same credentials, and installs them once

#### Scenario: The acknowledgement reply is lost

- **WHEN** the `installed` acknowledgement's reply is lost and the seller runs `connect --resume` within the window
- **THEN** the CLI sends the recorded acknowledgement again with the same request id and body, and records the provider's recorded outcome

#### Scenario: The CLI stops after writing the overlay

- **WHEN** the CLI stops after installing and before acknowledging
- **THEN** `connect --resume` checks the installed values and acknowledges them `installed`

#### Scenario: The CLI stops before the start is answered

- **WHEN** the CLI stops after recording a start and before its answer
- **THEN** `connect --resume` starts a new connection, and the earlier approval is left to expire

#### Scenario: A resume past the window

- **WHEN** a seller runs `connect --resume` for a `paid` operation after the provider's redemption window has passed
- **THEN** the CLI sends no request, rolls the unchanged overlay back from the operation's backup if it was written, and reports the `paid` connection lapsed

### Requirement: A registry write key is verified without a write

The CLI MUST verify a `registry-write` credential only through the registry's write-key
check, which writes nothing. Against a registry that does not serve the check, the
credential MUST be reported `installed`, not `verified`, naming the registry.

#### Scenario: A registry without the check

- **WHEN** a connection's registry answers the write-key check as an unknown route
- **THEN** the CLI reports that registry's key `installed`, names the registry, and acknowledges nothing `verified`

### Requirement: Readiness is checked without writing and reported as the storefront's claim

`check` MUST run the Payments and Mediation access checks, the settlement preflight, the
registry write-key check, the storefront endpoint's reachability and, for a paid
connection, payout status, none of which writes anything at any authority, and MUST print
one JSON document with no secret. Each check MUST report its name, `ok`,
`failed` or `not_run`, its code and its action. A check it did not run — one that does not
apply, or one its storefront does not supply — MUST be reported `not_run`, never `ok`. For a connected storefront it MUST then send its result as
`arkhai.storefront-connection-checks.v1` to the connection service, its one write, which
changes nothing at the registry, Payments, Mediation or the storefront. The document MUST
carry a `report` entry: `sent`, `failed` with its code, or `not_run` for a storefront with no
connection. `check` MUST exit 1 on any failed check or a failed report, still printing every
check's result. The check names are `payments`, `mediation`,
`settlement`, `registry_write`, `endpoint` and `payout`.

#### Scenario: A contact-only storefront

- **WHEN** an `introductions` storefront runs `check`
- **THEN** `payments`, `mediation` and `payout` are `not_run`, the others are judged, and nothing is written but the report

#### Scenario: A check the storefront does not supply

- **WHEN** a storefront's composition supplies no Mediation check
- **THEN** `check` reports `mediation` as `not_run`, never `ok`

#### Scenario: A failed check

- **WHEN** the Payments check is refused
- **THEN** `check` reports `payments` failed with its code, exits 1, and prints no credential

#### Scenario: The report fails

- **WHEN** every check passes and the connection service refuses or does not answer the report
- **THEN** `check` prints every check's result with `report` `failed` and its code, and exits 1

### Requirement: A replacement keeps the original credential until it is verified

`connect --replace` MUST start a connection naming the current one as the connection it
replaces, install over the old values keeping them in the operation's backup, and
acknowledge as the two-phase requirement says. A failed check MUST roll the overlay back as
the installation requirement allows and acknowledge nothing, so the replacement lapses and the original keeps its credentials.

#### Scenario: A failed replacement

- **WHEN** a replacement's Payments credential fails its check
- **THEN** the unchanged overlay is restored from the backup, nothing is acknowledged, and the original connection keeps working

### Requirement: Disconnect ends only the selected connection

`disconnect` MUST send the signed disconnect of the selected connection first and MUST
remove that connection's values from the overlay only once the answer says `revoking` or
`disconnected`. When the service cannot be reached, it MUST change nothing locally.

#### Scenario: The service cannot be reached

- **WHEN** a seller runs `disconnect` and the connection service does not answer
- **THEN** the overlay and the state record are unchanged and the command may be repeated

#### Scenario: A disconnect is answered

- **WHEN** the service answers the disconnect `disconnected`
- **THEN** the CLI removes only that connection's values from the overlay and its state

### Requirement: Connecting never publishes

No step of `connect`, `connect verify`, `check`, a replacement or `disconnect` MUST write a
listing to any registry.

#### Scenario: A connection is verified

- **WHEN** a connection is acknowledged `verified`
- **THEN** no listing has been written to any registry by the CLI
