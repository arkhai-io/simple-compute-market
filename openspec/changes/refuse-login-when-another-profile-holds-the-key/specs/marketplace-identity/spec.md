## MODIFIED Requirements

### Requirement: Durable local buyer profiles separate metadata from credentials

A buyer profile store MUST use the versioned XDG JSON schema, at version 2, and stable random profile UUIDs. Each named profile records one primary canonical principal, complete retained principal history, redacted credential references, lifecycle state, selection state, per-authority opaque payer bindings, and, for a profile written by account login, its account binding: the issuer, the account subject, and a session credential reference through the profile's provider, or `null` when no session is live. A profile login never wrote MUST carry no account binding, and an account binding MUST always carry all three members. Credential values and provider resources MUST NOT enter profile metadata.

Profile mutation MUST validate the complete candidate before fsynced atomic replacement under store serialization. Duplicate names, duplicate active principals, unsupported versions, malformed stores, permission failures, or interrupted writes MUST leave the last valid store unchanged. A candidate that breaks one of the store's invariants MUST be refused as a profile-store error naming the invariant, never raised as an untyped validation failure. A mutation that stored a secret and then fails MUST delete only the secrets the store, as it stands after the failure, does not name: a replacement that failed after it became visible MUST keep the secrets the visible store names, and when the store cannot be read after the failure nothing is deleted.

The first buyer command finding a version 1 store MUST migrate it to version 2 once, through the same staged, validated, atomic replacement, each version 1 profile becoming a version 2 profile with no account binding; a failed migration MUST leave the version 1 store unchanged and refuse buyer work until it succeeds. The runtime MUST read only version 2.

#### Scenario: A selected profile is restarted

- **WHEN** a buyer process restarts after profile creation or selection
- **THEN** it resolves the same stable profile UUID and primary public principal while loading the secret only from the exact referenced provider

#### Scenario: A version 1 store is migrated forward

- **WHEN** the CLI first runs against a version 1 store holding two profiles
- **THEN** the store becomes version 2 with the same two profiles, UUIDs, principals, history, references, selection and payer bindings, and neither profile has an account binding

#### Scenario: A migration is interrupted

- **WHEN** the migration to version 2 fails before its replacement commits
- **THEN** the version 1 store is unchanged and buyer work is refused until the migration succeeds

#### Scenario: An account binding lacks its session member

- **WHEN** a version 2 store holds a profile whose account binding carries an issuer and a subject but no `session` member
- **THEN** the store is refused as malformed, and the last valid store is unchanged

#### Scenario: A mutation would give one active principal to two profiles

- **WHEN** a profile mutation's candidate holds a principal that is active in two active profiles
- **THEN** the mutation is refused as a profile-store error naming the invariant, and the last valid store is unchanged

#### Scenario: A store replacement fails after it became visible

- **WHEN** a profile creation stores its secrets and the store's replacement fails after its rename, with the new store naming them already in place
- **THEN** the failure is reported, and the secrets the visible store names are kept

### Requirement: Login writes the account key into an account-bound profile

`market login` MUST keep the written-back key as the primary key of a profile bound to the issuer and account subject, storing the key and the refresh token through the profile's credential provider as two references and never in profile metadata. With no profile bound to that issuer and subject it MUST create one, named by `--profile` or `account`, and select it only when no profile is selected. Before creating it and before storing anything, login MUST refuse when another profile holds the key — an active profile with the key's principal among its non-retired principals, whether bound to the same account under another issuer, to another account, or to none — naming the key, that profile and its binding or its lack of one, and the remedy: retiring that profile and logging in again, under another name or after deleting the retired profile when the new profile would take its name. With a retired profile bound to the issuer and subject it MUST refuse, storing nothing, naming that profile, its binding and its retirement, and the remedy of deleting it and logging in again; it MUST NOT renew a retired profile. With an active profile already bound to the issuer and subject it MUST check the key's principal against the profile's primary and store the new refresh token at the same session reference while preserving the profile's metadata and key, and MUST refuse, naming both principals and storing nothing, when the key differs from the primary. It MUST refuse, storing nothing, when the name the new profile would take, `--profile`'s or `account`, belongs to another profile: naming both principals and the remedy when that profile is active and holds another key, and naming its retirement and the remedies of another name or deleting it when it is retired. It MUST NOT replace a profile's key, and MUST NOT change the issuer or the account subject of a profile's account binding once bound. It MUST refuse the environment provider, which cannot store. A login that refuses after sign-in, having kept no session, MUST revoke the newest refresh token it obtained at the issuer (RFC 7009), best effort: the refusal MUST say whether the session was revoked, and a revocation that fails MUST NOT replace the refusal or change its exit status. After reconciling the key with the sign-in grant's market certificate and storing the session, login MUST attempt to cache the exact certificate returned by that grant in the existing owner-only XDG certificate cache under the profile's session lock. On first login it MUST hold the lock before publishing the profile. The cache is disposable, and login MUST succeed if the cache write fails. Login MUST keep the certificate out of its output and profile metadata. `market logout` MUST first revoke the profile's refresh token at the issuer (RFC 7009), and only once the issuer answers `200` MUST delete the stored token and the cached certificate and set the session reference to `null`; it MUST keep the account binding and the key. When revocation fails — the issuer unreachable or any other status — logout MUST change nothing locally and MUST exit non-zero, naming the issuer and the failure, with the remedies of running it again or `market logout --local`. `market logout --local` MUST make the same local deletion without revoking and MUST warn that the issuer has not confirmed revocation. `market profile delete` MUST delete the session secret beside the key.

#### Scenario: A first login creates a profile

- **WHEN** a buyer with no profile bound to the account logs in with the keyring provider
- **THEN** a profile named `account` holds the account key as its primary, its account binding records the issuer, the subject and a session reference, the keyring holds the key and the refresh token, the profile is selected only if none was, and login attempts to cache the grant certificate owner-only

#### Scenario: A repeated login changes nothing else

- **WHEN** a buyer logs in again to the same account and the written-back key is the profile's primary
- **THEN** the bound profile's metadata and key are unchanged, the refresh token at its session reference is replaced, and login attempts to replace the cached certificate with this grant's

#### Scenario: A repeated login receives another key

- **WHEN** a buyer logs in again to the same account and the written-back key differs from the bound profile's primary
- **THEN** login refuses, naming both principals, stores nothing, leaves any cached certificate as it was, and revokes the session it obtained

#### Scenario: The profile bound to the account is retired

- **WHEN** the profile `account`, bound to the account at the configured issuer, has been retired, and the buyer runs `market login`
- **THEN** login refuses, naming `account`, its binding and its retirement, with the remedy of deleting it and logging in again; it stores nothing, revokes the session it obtained, and leaves `account` unchanged

#### Scenario: A profile bound to the account under an earlier issuer holds the key

- **WHEN** the profile `account` is bound to the same account at `https://accounts.example.net` with the account's key as its primary, and the buyer runs `market login` with `[Account] issuer` set to `https://id.example.net`
- **THEN** login refuses, naming the key, the profile `account` and its binding at `https://accounts.example.net`, with the remedy of retiring `account` and logging in under another name or after deleting it; it stores nothing, revokes the session it obtained, and leaves `account`, its key, its binding and its history unchanged

#### Scenario: A profile bound to no account holds the key

- **WHEN** the profile `imported`, bound to no account, holds the written-back key, and the buyer runs `market login`
- **THEN** login refuses, naming the key, the profile `imported` and that it is bound to no account, with the remedy of retiring `imported` and running `market login` again, and stores nothing

#### Scenario: Login names a profile holding another key

- **WHEN** a buyer runs `market login --profile local` and `local` holds a locally generated key
- **THEN** the command refuses, naming both principals, and leaves the profile, its key and its history unchanged

#### Scenario: Login would take a retired profile's name

- **WHEN** the retired profile `account` once held the account's key and the buyer runs `market login` with no profile holding the key
- **THEN** the command refuses, naming the retirement of `account` and the remedies of another name with `--profile` or deleting it, and stores nothing

#### Scenario: A refused login's session cannot be revoked

- **WHEN** login refuses after sign-in and the issuer answers the revocation of the session it obtained with `503`
- **THEN** the command reports the refusal with its exit status, adds that the session was not revoked, naming the issuer and the failure, and stores nothing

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
