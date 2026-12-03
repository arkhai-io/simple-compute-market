## ADDED Requirements

### Requirement: The account service rotates refresh tokens and the CLI keeps the newest

The account service contract MUST oblige the account service, on every refresh token grant, to issue a new refresh token in its answer beside the access token (RFC 9700's rotation for a public client). It MAY accept the refresh token the new one superseded within a reuse grace it fixes, and MUST refuse a superseded refresh token with `invalid_grant` once that grace has passed; it MAY then revoke every token of the session. The contract MUST NOT fix the grace's length. The CLI MUST store the refresh token every refresh returns at the profile's session reference, during login and whenever it refreshes a certificate, and MUST serialize its refreshes per profile: it MUST hold an exclusive lock on the profile's session across reading the refresh token, refreshing, and storing what the refresh returned, and, once it holds the lock, MUST read the session and the cached certificate again and use a certificate another process obtained meanwhile rather than refresh with the token that certificate's refresh superseded.

#### Scenario: A refresh rotates the session's token

- **WHEN** the CLI refreshes its certificate and the account service answers with a new refresh token
- **THEN** the CLI stores the new token at the profile's session reference, and its next refresh presents that token and succeeds

#### Scenario: A superseded token is presented after the grace

- **WHEN** a refresh token superseded by a rotation is presented once the account service's reuse grace has passed
- **THEN** the account service refuses it with `invalid_grant`

#### Scenario: Two commands refresh at once

- **WHEN** two `market` processes of one profile each need a fresh certificate at the same time, under an account service that rotates the refresh token and revokes the session on reuse past its grace
- **THEN** one refreshes and stores the new token while the other waits for the lock, then uses the certificate the first obtained, and the session's stored token is the newest the account service issued
