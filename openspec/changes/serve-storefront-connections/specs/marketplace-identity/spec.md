## ADDED Requirements

### Requirement: The storefront-connection consent and paid-grant wire is published as the account service's obligations

SCM MUST publish, through the identity kit, the account service's market-facing obligations for a storefront connection as versioned, reviewed producer vectors: the consent request naming exactly the connection, storefront, payee, credentials, registries, permissions and any replacement; the signed consent record and its refusals; the withdrawal signal; and the restricted paid grant's hand-off, recovery and exact revocation. The vectors MUST be synthetic. The wire MUST put no account certificate on the storefront, MUST NOT widen the buyer certificate, the account key or a buyer login or BFF grant, and MUST bind the original authenticated seller's express approval to the payee, the storefront and the exact request, including the account that approves a replacement. The account service MUST remain the authority for authorization, scope and custody, and a service consuming the wire MUST adopt it only through the account service's reviewed publication of an implementation that replays those vectors. The account service MUST bound the consent requests it accepts from a caller.

#### Scenario: A consent names more than the request

- **WHEN** a consent record names a credential, registry, permission or payee the request did not
- **THEN** the producer's vectors show the record refused and nothing issued

#### Scenario: A replacement is approved by another account

- **WHEN** a consent for a replacement is approved by an account other than the one that owns the replaced connection
- **THEN** the producer's vectors show the replacement refused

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
