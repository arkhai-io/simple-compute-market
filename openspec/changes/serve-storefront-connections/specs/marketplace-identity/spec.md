## ADDED Requirements

### Requirement: The account service's storefront-connection consent and paid-grant wire is decided by SCM

The account service MUST answer a storefront connection's consent request over an authenticated, encrypted channel, to a relying role and audience dedicated to the connection service, never the BFF caller, a buyer certificate or an account key. It MUST answer a consent record signed by a dedicated connection-consent signer, distinct from the login issuer keys, naming exactly the connection, storefront name, base URL and principal fingerprint, payee, credentials and permissions, registries, any replacement and the approval's validity, and MUST refuse a record that names more than the request. It MUST let the seller approve only on its `/connect` page behind the existing login, showing the storefront's principal fingerprint for comparison with the CLI's, and MUST put no account certificate on the storefront. It MUST answer one signed consent-state read carrying the approval's state and the standing record's, and the withdrawal. It MUST hand the restricted paid grant to the connection service once, keep no copy of its secret, never re-mint it automatically on a lost or ambiguous hand-off, answer a repeat of the hand-off with a receipt without a secret, and revoke by exact id with confirmation. It MUST supersede a pending start's device code on that start's repeat. The approval MUST bound original issuance and delivery alone, and the standing record MUST authorize no later issuance. The account service MUST bound the consent requests it accepts from a caller. SCM publishes these obligations as synthetic, reviewed producer vectors through the identity kit, and a service consuming the wire MUST adopt it only through the account service's reviewed publication of an implementation that replays them. The wire MUST NOT widen the buyer certificate, the account key or a buyer login or BFF grant.

#### Scenario: A consent names more than the request

- **WHEN** a consent record names a credential, registry, permission or payee the request did not
- **THEN** the producer's vectors show the record refused and nothing issued

#### Scenario: A replacement is approved by another account

- **WHEN** a consent for a replacement is approved by an account other than the one that owns the replaced connection
- **THEN** the producer's vectors show the replacement refused

#### Scenario: A record is signed by a login issuer key

- **WHEN** a consent record is signed by a key that signs account certificates
- **THEN** the producer's vectors show the record refused

#### Scenario: The paid grant's hand-off is repeated

- **WHEN** the hand-off of a paid grant is repeated under the same attempt id
- **THEN** the producer's vectors show a receipt without a secret, no second key, and the exact-id revocation confirmed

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
