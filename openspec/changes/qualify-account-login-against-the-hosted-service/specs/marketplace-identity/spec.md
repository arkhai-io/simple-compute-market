## ADDED Requirements

### Requirement: The account service rotates refresh tokens and the CLI keeps the newest

The account service contract MUST oblige the account service, on every refresh token grant, to issue a new refresh token in its answer beside the access token (RFC 9700's rotation for a public client). It MUST refuse a refresh token that a newer one superseded with `invalid_grant`, at any time. When a superseded refresh token is presented after a reuse grace the account service fixes, which runs from the refresh that superseded it, it MUST revoke the session's refresh token and every access token the account service itself checks, such as the writeback token; it MAY revoke them when one is presented within the grace. A market certificate the session already issued stays valid at a verifier, which verifies it offline, until its `exp`. The contract MUST NOT fix the grace's length. The CLI MUST store the refresh token every refresh returns at the profile's session reference, during login and whenever it refreshes a certificate; when a refresh token a certificate refresh returned cannot be stored, the CLI MUST still use the certificate that refresh returned for the command and MUST warn, naming the issuer, that the session was not kept and `market login` is needed. The CLI MUST serialize its refreshes per profile: it MUST hold an exclusive lock on the profile's session across reading the refresh token, refreshing, and storing what the refresh returned, and, once it holds the lock, MUST read the session and the cached certificate again and use a certificate another process obtained meanwhile rather than refresh with the token that certificate's refresh superseded.

#### Scenario: A refresh rotates the session's token

- **WHEN** the CLI refreshes its certificate and the account service answers with a new refresh token
- **THEN** the CLI stores the new token at the profile's session reference, and its next refresh presents that token and succeeds

#### Scenario: A superseded token is presented within the grace

- **WHEN** a refresh token superseded by a rotation is presented before the account service's reuse grace has passed
- **THEN** the account service refuses it with `invalid_grant`

#### Scenario: A superseded token is presented after the grace

- **WHEN** a refresh token superseded by a rotation is presented once the account service's reuse grace has passed
- **THEN** the account service refuses it with `invalid_grant` and revokes the session's refresh token and the access tokens it checks itself, so the session's current refresh token is refused `invalid_grant` too, while a market certificate the session already issued verifies until its `exp`

#### Scenario: A rotated token cannot be stored

- **WHEN** the CLI refreshes its certificate, the account service answers with a new refresh token, and storing it at the profile's session reference fails
- **THEN** the command uses the certificate the refresh returned and warns, naming the issuer, that the session was not kept and `market login` is needed

#### Scenario: Two commands refresh at once

- **WHEN** two `market` processes of one profile each need a fresh certificate at the same time, under an account service that rotates the refresh token, refuses a superseded one, and revokes the session on its reuse past its grace
- **THEN** one refreshes and stores the new token while the other waits for the lock, then uses the certificate the first obtained, and the session's stored token is the newest the account service issued

## MODIFIED Requirements

### Requirement: Login writes the account key into an account-bound profile

`market login` MUST keep the written-back key as the primary key of a profile bound to the issuer and account subject, storing the key and the refresh token through the profile's credential provider as two references and never in profile metadata. With no profile bound to that issuer and subject it MUST create one, named by `--profile` or `account`, and select it only when no profile is selected. With a profile already bound to them it MUST check the key's principal against the profile's primary and store the new refresh token at the same session reference while preserving the profile's metadata and key, and MUST refuse, naming both principals and storing nothing, when the key differs from the primary. It MUST refuse, naming both principals and the remedy, when `--profile` names a profile whose primary is another key, and MUST NOT replace a profile's key. It MUST refuse the environment provider, which cannot store. After reconciling the key with the sign-in grant's market certificate and storing the session, login MUST attempt to cache the exact certificate returned by that grant in the existing owner-only XDG certificate cache under the profile's session lock. On first login it MUST hold the lock before publishing the profile. The cache is disposable, and login MUST succeed if the cache write fails. Login MUST keep the certificate out of its output and profile metadata. `market logout` MUST first revoke the profile's refresh token at the issuer (RFC 7009), and only once the issuer answers `200` MUST delete the stored token and the cached certificate and set the session reference to `null`; it MUST keep the account binding and the key. When revocation fails — the issuer unreachable or any other status — logout MUST change nothing locally and MUST exit non-zero, naming the issuer and the failure, with the remedies of running it again or `market logout --local`. `market logout --local` MUST make the same local deletion without revoking and MUST warn that the issuer has not confirmed revocation. `market profile delete` MUST delete the session secret beside the key.

#### Scenario: A first login creates a profile

- **WHEN** a buyer with no profile bound to the account logs in with the keyring provider
- **THEN** a profile named `account` holds the account key as its primary, its account binding records the issuer, the subject and a session reference, the keyring holds the key and the refresh token, the profile is selected only if none was, and login attempts to cache the grant certificate owner-only

#### Scenario: A repeated login changes nothing else

- **WHEN** a buyer logs in again to the same account and the written-back key is the profile's primary
- **THEN** the bound profile's metadata and key are unchanged, the refresh token at its session reference is replaced, and login attempts to replace the cached certificate with this grant's

#### Scenario: A repeated login receives another key

- **WHEN** a buyer logs in again to the same account and the written-back key differs from the bound profile's primary
- **THEN** login refuses, naming both principals, and stores nothing, leaving any cached certificate as it was

#### Scenario: Login names a profile holding another key

- **WHEN** a buyer runs `market login --profile local` and `local` holds a locally generated key
- **THEN** the command refuses, naming both principals, and leaves the profile, its key and its history unchanged

#### Scenario: A buyer logs out

- **WHEN** a buyer runs `market logout`
- **THEN** the refresh token is revoked at the issuer and deleted, the cached certificate is deleted, the profile's session reference becomes `null`, and the profile, its account binding and its key remain

#### Scenario: Logout cannot reach the issuer

- **WHEN** a buyer runs `market logout` and the issuer is unreachable or answers its revocation with `503`
- **THEN** the command exits non-zero naming the issuer and the failure and the remedies, and the refresh token, the cached certificate and the session reference are unchanged

#### Scenario: A buyer logs out locally

- **WHEN** a buyer runs `market logout --local`
- **THEN** the command sends no revocation, deletes the refresh token and the cached certificate, sets the session reference to `null`, and warns that the issuer has not confirmed revocation

#### Scenario: The sign-in certificate cannot be cached

- **WHEN** login reconciles the written-back key with the grant certificate and stores the session, and the certificate cache cannot be written
- **THEN** login succeeds and the stored session can be used to obtain a certificate later
