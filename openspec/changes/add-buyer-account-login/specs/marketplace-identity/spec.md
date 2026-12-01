## ADDED Requirements

### Requirement: The buyer CLI logs in to its configured account service

`market login` MUST act as an OAuth 2.0 public client of the account service the buyer's configuration names in `[Account] issuer`, with its `client_id`, and MUST NOT log in to an issuer taken from a registry or any other counterparty. It MUST read the issuer's authorization server metadata (RFC 8414) and sign in with the authorization code grant and PKCE over a loopback redirect (RFC 7636, RFC 8252), or with the device authorization grant (RFC 8628) when asked for it. With the refresh token it obtains, it MUST request access tokens by resource indicator (RFC 8707): one for the account service's own API, with which it fetches the account key, and one for the market, which is the account certificate. A configured `[Account] ca_bundle_path` MUST be trusted only by the login client. The repository MUST publish the account service contract the CLI consumes — the metadata it reads, the grants, the resource indicators, key writeback, revocation and the account certificate — as these requirements and test vectors, which a double of the account service mirrors.

#### Scenario: A buyer logs in through a browser

- **WHEN** a buyer configured with an issuer runs `market login` and completes the issuer's sign-in in the browser
- **THEN** the CLI obtains a refresh token by the authorization code grant with PKCE on a loopback redirect, and an access token for the market and one for the account service

#### Scenario: A buyer logs in on a machine with no browser

- **WHEN** a buyer runs `market login --device` and approves the user code the CLI prints
- **THEN** the CLI obtains its tokens by the device authorization grant

#### Scenario: No issuer is configured

- **WHEN** a buyer runs `market login` with no `[Account] issuer`
- **THEN** the command refuses before any request, naming the missing setting, and logs in nowhere

### Requirement: Login writes the account key into an account-bound profile

`market login` MUST fetch the account's Ed25519 key from the account service and keep it as the primary key of a profile bound to the issuer and account subject, storing the key and the refresh token through the profile's credential provider as two references and never in profile metadata. With no profile bound to that issuer and subject it MUST create one, named by `--profile` or `account`, and select it only when no profile is selected. With a profile already bound to them it MUST check the fetched key's principal against the profile's primary and refresh the stored session, changing nothing else. It MUST refuse, naming both principals and the remedies, when `--profile` names a profile whose primary is another key, and MUST NOT replace a profile's key. It MUST refuse the environment provider, which cannot store. `market logout` MUST revoke the profile's refresh token at the issuer (RFC 7009) and delete the stored token, and MUST keep the profile's key.

#### Scenario: A first login creates a profile

- **WHEN** a buyer with no profile bound to the account logs in with the keyring provider
- **THEN** a profile named `account` holds the account key as its primary, its metadata records the issuer and subject, the keyring holds the key and the refresh token, and the profile is selected only if none was

#### Scenario: A repeated login changes nothing

- **WHEN** a buyer logs in again to the same account
- **THEN** the bound profile's primary principal is unchanged and only its stored session is refreshed

#### Scenario: Login names a profile holding another key

- **WHEN** a buyer runs `market login --profile local` and `local` holds a locally generated key
- **THEN** the command refuses, naming both principals, and leaves the profile, its key and its history unchanged

#### Scenario: A buyer logs out

- **WHEN** a buyer runs `market logout`
- **THEN** the refresh token is revoked at the issuer and deleted, and the profile and its key remain

### Requirement: An account certificate binds an Ed25519 key to an Arkhai account

An account certificate MUST be a JWT access token (RFC 9068) signed with `EdDSA`, whose `iss` is the issuing account service, `sub` the Arkhai account's UUID, `aud` the market audience the verifier configures for that issuer, `iat` and `exp` its issue and expiry instants, and `cnf.jkt` (RFC 7800) the RFC 7638 thumbprint of the bound key's JWK. The identity capability MUST derive that thumbprint from an Ed25519 principal, whose JWK is `{"crv":"Ed25519","kty":"OKP","x":<the principal's identifier>}`; an EIP-191 principal MUST NOT be bound. A verifier MUST accept a certificate only when its `typ` is `at+jwt`, its `alg` `EdDSA`, its issuer one the verifier's configuration trusts, its signature valid under one of that issuer's configured keys, its `aud` that issuer's configured audience, its `exp` later than the verifier's instant from its process time source with no leeway, its `exp` no more than the issuer's configured maximum lifetime after its `iat`, its `sub` present, and its `cnf.jkt` equal to the thumbprint of the request's signing principal. It MUST ignore claims it does not read, and MUST return the certificate's verified issuer, subject, principal and expiry.

#### Scenario: A certificate bound to the signing key verifies

- **WHEN** a request signed by an Ed25519 principal presents an unexpired certificate from a trusted issuer whose `cnf.jkt` is that principal's thumbprint
- **THEN** verification returns the issuer, the account subject, the principal and the expiry

#### Scenario: A certificate is presented by another key

- **WHEN** a request signed by one principal presents a certificate whose `cnf.jkt` is another principal's thumbprint
- **THEN** verification refuses it as not bound to the signing key

#### Scenario: A certificate expires at the verifier's instant

- **WHEN** a certificate's `exp` equals the verifier's current instant
- **THEN** verification refuses it as expired, with no leeway

#### Scenario: A certificate comes from an untrusted issuer or key

- **WHEN** a certificate names an issuer the verifier does not trust, or is signed by a key its trusted issuer's configuration does not list
- **THEN** verification refuses it

#### Scenario: A certificate outlives the verifier's bound

- **WHEN** a certificate's `exp` lies 7200 seconds after its `iat` and its issuer's configured maximum lifetime is 3600 seconds
- **THEN** verification refuses it

#### Scenario: A certificate carries claims the verifier does not read

- **WHEN** an otherwise valid certificate carries a `roles` claim
- **THEN** verification ignores the claim and accepts the certificate

### Requirement: An account certificate travels in a covered field

A request admitted by an account certificate MUST carry the certificate, in its compact serialization, in the `Market-Admission` field, which the `arkhai.market-request-signature.v3` signature MUST cover after `market-request-origin` and before `content-digest`. The profile MUST accept exactly four covered lists — with or without `market-resource`, and with or without `market-admission` — and the route and the authority's declared admission MUST determine which a request uses. A request MUST carry `Market-Admission` exactly when its operation accepts a certificate, the authority declares that it gates the write, and the caller admits by certificate rather than another credential. A refusal of a certificate MUST be signed, with body code `admission_required` (403) when a gated write presents no admission, `admission_refused` (403) naming the failed check when a certificate fails verification, and `admission_not_accepted` (400) when an operation that accepts no certificate carries one; these codes MUST be among the identity kit's wire names.

#### Scenario: A certificate is replaced in transit

- **WHEN** an intermediary replaces a request's `Market-Admission` value with another certificate
- **THEN** the request's signature fails and nothing runs

#### Scenario: A certificate is placed outside the profile's order

- **WHEN** a request covers `market-admission` after `content-digest`
- **THEN** the authority refuses it as malformed

#### Scenario: An operation that accepts no certificate carries one

- **WHEN** a request for an operation that accepts no certificate carries `Market-Admission`
- **THEN** the authority refuses it with a signed 400 `admission_not_accepted`

### Requirement: The CLI keeps its certificate fresh and never sends without one

The CLI MUST fetch an account certificate only when a request needs one, MUST cache it owner-only in its XDG state directory, and MUST refresh it through the profile's refresh token when less than twice the configured request skew remains before its `exp`. When it cannot obtain a fresh certificate — the issuer unreachable, the refresh token expired or revoked — a command whose request needs one MUST fail before sending that request, naming the issuer and the remedy, and MUST NOT send the request without it; a command needing no certificate MUST be unaffected.

#### Scenario: A certificate nears expiry

- **WHEN** a command needs a certificate and the cached one expires in 500 seconds under a 300-second skew
- **THEN** the CLI refreshes it before signing the request

#### Scenario: The issuer cannot be reached

- **WHEN** a command needs a certificate, the cached one has expired and the issuer does not answer
- **THEN** the command fails before sending the request, naming the issuer, and sends nothing

#### Scenario: A read needs no certificate

- **WHEN** the issuer is unreachable and the buyer runs a listing read
- **THEN** the read is signed and sent as usual

## MODIFIED Requirements

### Requirement: Durable local buyer profiles separate metadata from credentials

A buyer profile store MUST use the versioned XDG JSON schema, at version 2, and stable random profile UUIDs. Each named profile records one primary canonical principal, complete retained principal history, redacted credential references, lifecycle state, selection state, per-authority opaque payer bindings, and, for a profile written by account login, its account binding: the issuer and the account subject. Credential values and provider resources MUST NOT enter profile metadata.

Profile mutation MUST validate the complete candidate before fsynced atomic replacement under store serialization. Duplicate names, duplicate active principals, unsupported versions, malformed stores, permission failures, or interrupted writes MUST leave the last valid store unchanged.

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

### Requirement: Buyer credential providers are exact and closed

Durable buyer signing credentials MUST use exactly one approved provider: OS keyring, owner-only regular secret file, or an explicitly named environment variable. No provider fallback, default raw value, symlink traversal, secret copying, or value persistence is permitted, except that the keyring and secret-file providers MUST offer a `store` operation for exactly a key or a refresh token that the configured account service delivered at login, writing it under the profile's exact reference with the same owner, mode and no-follow checks as generation. The environment provider MUST NOT store. File locators MUST be absolute and pass owner and mode checks at use time.

#### Scenario: The exact provider is unavailable

- **WHEN** the selected credential reference cannot be resolved
- **THEN** buyer work fails with bounded provider/reference context and does not attempt another provider or expose the value

#### Scenario: Login stores a delivered key in a secret file

- **WHEN** login stores a written-back key with the secret-file provider at an absolute path
- **THEN** the file is created owner-only without following a symlink, and loading it yields the same principal

#### Scenario: The environment provider is asked to store

- **WHEN** login is asked to store a key through the environment provider
- **THEN** the provider refuses and nothing is written

### Requirement: A signed message retained as evidence verifies offline as a record

A party that keeps, as evidence, a version 3 signed request bound to an authority by `Market-Audience`, or the signed response that answers one, MUST keep it as the exact body bytes and a record of the message's signed values, carrying no header: for a request, `protocol` (the signature's tag), `principal` (the complete principal as one string), `role`, `method`, `query` (the covered `@query` value, `?` where the request had no query), `operation`, `resource` exactly when the request carried one, `request_id`, `timestamp` (the signature's `created`), `origin`, `audience` (each member a complete principal as one string), `admission` (the covered `Market-Admission` value) exactly when the request carried one, and `proof` (the signature value); for a response, `protocol`, `principal`, `status`, `timestamp`, `proof`, and the method, operation, resource where present, and request ID of the request it answers. The record MUST NOT keep a digest, which a verifier computes from the body. The identity capability MUST verify a request record and a response record from the record, the body and the principals trusted for it, rebuilding the signature base, checking the proof under the principal's scheme and the principal against the trusted set, and MUST apply no freshness and no audience membership. Request verification MUST check an expected role the caller gives; a version 3 response signs no role, so response verification MUST take none and binds the response's signer by the exact trusted principals alone, and MUST NOT check the role a version 2 response envelope signs. It MUST verify a version 2 record through the same operation, selecting the verifier by the record's `protocol`. A signed delivery covering `@target-uri` in place of `Market-Audience` is outside this requirement: the change that first keeps one as evidence defines its record.

#### Scenario: A buyer verifies a seller's publication long after it was signed

- **WHEN** a buyer verifies a listing's version 3 publication record, signed days earlier, with the listing's publisher principals
- **THEN** the proof, body digest, principal, operation and timestamp verify, and no freshness window applies

#### Scenario: A retained record is altered

- **WHEN** any value of a retained request record, or its body, differs from what was signed
- **THEN** verification fails

#### Scenario: A version 2 record and a version 3 record are verified alike

- **WHEN** a consumer verifies a retained version 2 envelope and a version 3 record through the identity capability's evidence verification
- **THEN** each verifies under its own protocol and returns the same view: principal, timestamp, operation, resource, request ID, and the role for a request or the status for a response

#### Scenario: An end acknowledgement's response is verified without a role

- **WHEN** a buyer verifies an end-delivery receipt's version 3 response record with the Agreement's seller as the only trusted principal
- **THEN** the response verifies by that principal, and no role is asked of it or checked

#### Scenario: A request admitted by certificate is verified as evidence

- **WHEN** a party verifies the retained record of a request that carried `Market-Admission`, its `admission` value kept
- **THEN** the signature base is rebuilt with the admission and the record verifies, and the same record without `admission` fails
