## ADDED Requirements

### Requirement: The buyer CLI logs in to its configured account service over verified TLS

`market login` MUST act as an OAuth 2.0 public client of the account service the buyer's configuration names in `[Account] issuer`, with its `client_id`, and MUST NOT log in to an issuer taken from a registry or any other counterparty. It MUST read the issuer's authorization server metadata (RFC 8414) and sign in with the authorization code grant and PKCE over a loopback redirect (RFC 7636, RFC 8252), or with the device authorization grant (RFC 8628) when asked for it. With the refresh token it obtains, it MUST request access tokens by resource indicator (RFC 8707): one whose resource is the metadata's `arkhai_key_writeback_endpoint`, with which it fetches the account key, and one for the market, `urn:arkhai:market`, which is the account certificate. The configured issuer MUST be an `https` URL, the metadata's `issuer` MUST equal it exactly, and every endpoint the metadata names — authorization, token, device authorization, revocation and writeback — MUST be `https` and verified against the system roots or the configured `[Account] ca_bundle_path`, which only the login client trusts; login MUST refuse before sending anything when any of these fails, and no setting MAY admit plain HTTP. The loopback redirect, the CLI's own listener, is exempt. The repository MUST publish the account service contract the CLI consumes — the metadata it reads, the grants, the resource indicators, key writeback, revocation and the account certificate — as these requirements and test vectors, which a double of the account service mirrors.

#### Scenario: A buyer logs in through a browser

- **WHEN** a buyer configured with an `https` issuer runs `market login` and completes the issuer's sign-in in the browser
- **THEN** the CLI obtains a refresh token by the authorization code grant with PKCE on a loopback redirect, and an access token for the market and one for the writeback endpoint

#### Scenario: A buyer logs in on a machine with no browser

- **WHEN** a buyer runs `market login --device` and approves the user code the CLI prints
- **THEN** the CLI obtains its tokens by the device authorization grant

#### Scenario: No issuer is configured

- **WHEN** a buyer runs `market login` with no `[Account] issuer`
- **THEN** the command refuses before any request, naming the missing setting, and logs in nowhere

#### Scenario: The issuer is configured over plain HTTP

- **WHEN** a buyer's `[Account] issuer` is `http://accounts.example.net`
- **THEN** login refuses before sending any request, naming the scheme

#### Scenario: The metadata names another issuer or a plain-HTTP endpoint

- **WHEN** the configured issuer's metadata states an `issuer` other than the configured one, or names a token or writeback endpoint whose scheme is `http`
- **THEN** login refuses before sending its sign-in or any token, naming the value that disagrees

### Requirement: The account service writes back an account's one key

The account service contract MUST define key writeback as obligations of the account service. The account service MUST name its writeback endpoint in its authorization server metadata as `arkhai_key_writeback_endpoint`, at an `https` URL. It MUST answer a `GET` carrying `Authorization: Bearer` with an access token whose resource is that endpoint (RFC 6750), no body and no query, and MUST refuse a request carrying a query with `400`. It MUST answer `200` with `Content-Type: application/json` and `Cache-Control: no-store`, whose body is exactly the object `{"format": "arkhai.account-key-writeback.v1", "sub": <the account UUID the token names>, "key": <the account's Ed25519 private JWK, RFC 8037, with members kty, crv, x and d>}`, and MUST answer an unusable token with RFC 6750's `401 invalid_token` or `403 insufficient_scope`. It MUST hold exactly one current key per account, return that key, bind that key in every certificate it issues for the account, and MUST NOT rotate it before buyers hold their own keys. It MUST issue certificates whose `exp` lies 30 minutes after issue. The CLI MUST refuse a writeback answer, storing nothing, when a member is missing or extra, the `format` is another, the key is not Ed25519, or `x` is not the public key of `d`, and MUST report an error status naming the issuer and the status. Before writing any profile state, login MUST require the writeback `sub` to equal the market certificate's `sub` and the key's thumbprint to equal its `cnf.jkt`, and MUST refuse a mismatch, naming the two values that disagree, storing nothing.

#### Scenario: Writeback returns the account's key

- **WHEN** login sends the writeback request with its access token and the account service answers the exact body with the account's key
- **THEN** the key's thumbprint equals the market certificate's `cnf.jkt`, its `sub` the certificate's `sub`, and login stores the key

#### Scenario: A writeback request carries a query

- **WHEN** a client sends the writeback request with `?account=7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77`
- **THEN** the account service answers `400` and returns no key

#### Scenario: Writeback returns a body with an extra member

- **WHEN** the writeback answer carries a `keys` member beside `key`
- **THEN** login refuses the answer and stores nothing

#### Scenario: Writeback returns a key the certificate does not bind

- **WHEN** the written-back key's thumbprint differs from the market certificate's `cnf.jkt`
- **THEN** login refuses, naming both values, and writes no profile state

### Requirement: Login writes the account key into an account-bound profile

`market login` MUST keep the written-back key as the primary key of a profile bound to the issuer and account subject, storing the key and the refresh token through the profile's credential provider as two references and never in profile metadata. With no profile bound to that issuer and subject it MUST create one, named by `--profile` or `account`, and select it only when no profile is selected. With a profile already bound to them it MUST check the key's principal against the profile's primary and store the new refresh token at the same session reference, changing nothing else, and MUST refuse, naming both principals and storing nothing, when the key differs from the primary. It MUST refuse, naming both principals and the remedy, when `--profile` names a profile whose primary is another key, and MUST NOT replace a profile's key. It MUST refuse the environment provider, which cannot store. `market logout` MUST first revoke the profile's refresh token at the issuer (RFC 7009), and only once the issuer answers `200` MUST delete the stored token and the cached certificate and set the session reference to `null`; it MUST keep the account binding and the key. When revocation fails — the issuer unreachable or any other status — logout MUST change nothing locally and MUST exit non-zero, naming the issuer and the failure, with the remedies of running it again or `market logout --local`. `market logout --local` MUST make the same local deletion without revoking and MUST warn that the issuer has not confirmed revocation. `market profile delete` MUST delete the session secret beside the key.

#### Scenario: A first login creates a profile

- **WHEN** a buyer with no profile bound to the account logs in with the keyring provider
- **THEN** a profile named `account` holds the account key as its primary, its account binding records the issuer, the subject and a session reference, the keyring holds the key and the refresh token, and the profile is selected only if none was

#### Scenario: A repeated login changes nothing else

- **WHEN** a buyer logs in again to the same account and the written-back key is the profile's primary
- **THEN** the bound profile's primary principal is unchanged and only the refresh token at its session reference is replaced

#### Scenario: A repeated login receives another key

- **WHEN** a buyer logs in again to the same account and the written-back key differs from the bound profile's primary
- **THEN** login refuses, naming both principals, and stores nothing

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

### Requirement: An account certificate binds an Ed25519 key to an Arkhai account

An account certificate MUST be a JWT access token (RFC 9068) signed with `EdDSA`, whose `iss` is the issuing account service, `sub` the Arkhai account's UUID, `aud` the market audience the verifier configures for that issuer, `iat` and `exp` its issue and expiry instants, and `cnf.jkt` (RFC 7800) the RFC 7638 thumbprint of the bound key's JWK. The identity capability MUST derive that thumbprint from an Ed25519 principal, whose JWK is `{"crv":"Ed25519","kty":"OKP","x":<the principal's identifier>}`; an EIP-191 principal MUST NOT be bound. A verifier MUST accept a certificate only when its `typ` is `at+jwt`, its `alg` `EdDSA`, its issuer one the verifier's configuration trusts, its signature valid under one of that issuer's configured keys, its `aud` that issuer's configured audience, its `exp` later than the verifier's instant and no later than that instant plus the issuer's configured maximum lifetime, both read from its process time source with no leeway, its `iat` and `sub` present, and its `cnf.jkt` equal to the thumbprint of the request's signing principal; it MUST NOT compare `iat` with its instant. It MUST ignore claims it does not read, and MUST return the certificate's verified issuer, subject, principal and expiry.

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

- **WHEN** a certificate's `exp` lies 7200 seconds after the verifier's instant and its issuer's configured maximum lifetime is 3600 seconds
- **THEN** verification refuses it

#### Scenario: A certificate is dated in the future

- **WHEN** a certificate's `iat` lies a year after the verifier's instant and its `exp` 30 minutes after that `iat`
- **THEN** verification refuses it as outliving the verifier's bound

#### Scenario: A certificate carries claims the verifier does not read

- **WHEN** an otherwise valid certificate carries a `roles` claim
- **THEN** verification ignores the claim and accepts the certificate

#### Scenario: A certificate is presented by an EIP-191 signer

- **WHEN** a request signed by an EIP-191 principal carries a certificate
- **THEN** verification refuses it, since no thumbprint is derived from an address

### Requirement: Every authority authenticates the signer's account in its admission core

Every authority's admission core MUST verify a request's `Market-Account` certificate, as "An account certificate binds an Ed25519 key to an Arkhai account" requires, against the account issuers the authority configures, after the request's role and principal are checked and before its replay reservation, on every route alike. An authority configuring no issuer MUST refuse every certificate. A request whose certificate fails MUST be refused before dispatch with a signed 401 whose body code is `account_certificate_refused` and whose `check` names the first failed check, in the order `malformed`, `principal_scheme`, `issuer_not_trusted`, `signature`, `audience`, `expired`, `lifetime`, `not_bound`; the code MUST be among the identity kit's refusal codes. A verified certificate MUST add the verified account — issuer, subject, principal and expiry — to the admitted request, beside the principal; a request carrying no certificate MUST be admitted with no account. The certificate MUST state no grant: what an authenticated account may do is each route's policy. The request hash an authority reserves a request under MUST NOT include `Market-Account`, so an exact retry re-signed with another certificate, or with none, is the same request, and the authority MUST verify whatever certificate each arrival carries against its own instant.

#### Scenario: A registry authenticates an account

- **WHEN** a request to a registry trusting an issuer carries a valid certificate from it, bound to the signing principal
- **THEN** the admitted request carries that account's issuer, subject, principal and expiry, and the route's policy decides what it grants

#### Scenario: An authority trusting no issuer receives a certificate

- **WHEN** a request to a storefront, which configures no account issuer, carries a valid certificate
- **THEN** the storefront refuses it with a signed 401 whose body code is `account_certificate_refused` and whose check is `issuer_not_trusted`, and no handler runs

#### Scenario: A certificate has expired at the authority

- **WHEN** a request carries a certificate whose `exp` has passed at the authority's instant
- **THEN** the authority refuses it with a signed 401 `account_certificate_refused` whose check is `expired`, before reserving the request

#### Scenario: A request carries no certificate

- **WHEN** an account-bound buyer's request carries no `Market-Account`
- **THEN** the authority admits it with no account, and the route's policy decides as for any principal

#### Scenario: An exact retry carries a refreshed certificate

- **WHEN** a recorded write's acknowledgement is lost, its certificate expires, and the buyer repeats the same request re-signed with a refreshed certificate
- **THEN** the authority verifies the refreshed certificate and answers the recorded outcome, and does not treat the retry as changed reuse

### Requirement: The CLI attaches its certificate wherever a registry trusts its issuer

The CLI MUST read each registry's descriptor once per command, before its first signed request there, and MUST NOT carry a descriptor across commands. When the selected profile is bound to an account and the descriptor's `accountIssuers` lists its issuer, the CLI MUST carry its account certificate on every request to that registry, and MUST NOT carry one to an authority whose descriptor does not list its issuer. It MUST cache the certificate owner-only in its XDG state directory and MUST refresh it through the profile's refresh token when less than twice the configured request skew remains before its `exp`. When it cannot obtain a fresh certificate — the issuer unreachable, the refresh token expired or revoked, or no session — it MUST send the request without `Market-Account` and warn, naming the issuer and the remedy, and when such a request is refused with `admission_required` it MUST report the refusal with the issuer and the remedy. A refused request's outcome is recorded, so the CLI MUST send any replacement under a new request ID.

#### Scenario: A certificate nears expiry

- **WHEN** a command sends a request to a registry trusting the profile's issuer and the cached certificate expires in 500 seconds under a 300-second skew
- **THEN** the CLI refreshes the certificate before signing the request

#### Scenario: The issuer cannot be reached during a read

- **WHEN** the cached certificate has expired, the issuer does not answer, and the buyer runs a listing read at a registry trusting its issuer
- **THEN** the read is signed without `Market-Account` and succeeds, and the CLI warns, naming the issuer and `market login`

#### Scenario: The issuer cannot be reached during a gated write

- **WHEN** the CLI cannot obtain a certificate and sends a gated write on a route that grants to accounts, with no write key
- **THEN** the registry refuses it with `admission_required`, and the CLI reports that the certificate could not be obtained, naming the issuer and the remedy

#### Scenario: A registry does not trust the profile's issuer

- **WHEN** a registry's descriptor lists no issuer
- **THEN** the CLI sends its requests there without `Market-Account`

## MODIFIED Requirements

### Requirement: Body-bound authenticated request and response version

Every authenticated request MUST use the `arkhai.market-request-signature.v3` profile of RFC 9421 HTTP Message Signatures, with RFC 9530 `Content-Digest` over the request body bytes. Its signature MUST cover the HTTP method, RFC 9421's `@query` — the request's query string exactly as sent with its leading `?`, or `?` alone where the request has no query — the content digest, and the covered fields `Market-Role`, `Market-Operation`, `Market-Resource`, `Market-Audience`, `Market-Request-ID`, `Market-Request-Origin` and `Market-Account`, in that order; its `keyid` MUST be the complete principal, its `created` parameter the signing instant, and its `tag` the profile. A request MUST carry `Market-Resource`, naming the object its operation acts on, exactly when its operation acts on one object; a request for an operation with no target object MUST carry no `Market-Resource`, and the route, not the request, determines which kind its operation is. A request MUST carry `Market-Account`, the compact serialization of an account certificate, exactly when its signer authenticates an account: that choice is part of the request's kind, declared by its covered list, so a request addressed by `Market-Audience` MUST use exactly one of four covered lists — with or without `market-resource`, and with or without `market-account` — and its presence MUST NOT depend on the route, the authority's configuration, or another field's value. A signed delivery covering `@target-uri` MUST NOT carry `Market-Account`, and a public operation's request carrying it MUST be refused as malformed. Responses MUST NOT cover `Market-Account`. The profile MUST accept one spelling of everything it signs — the covered components in the profile's order, the signature parameters `created`, `keyid`, `tag` in that order, the audience in its canonical list serialization, and one `sha-256` `Content-Digest` — and MUST refuse any other spelling as malformed. The authority MUST verify `@query` against the raw query string it received, never a re-encoding, so that every query value is signed, and a typed client MUST send exactly the query string it signed. The route boundary MUST derive the expected operation and resource from the request independently of proxy path spelling, and the authority MUST refuse a request whose stated operation or resource differs from what the route derives.

`Market-Request-Origin` MUST be the request's first signing instant, unchanged on every retry under the same request ID while each re-signing carries a fresh `created`; it MUST NOT be later than the authority's instant plus the configured skew, except on a time-setting operation mounted under injected time, which "The time-setting operation is exempt from request freshness" governs. `Market-Audience` MUST list the principals the caller would accept the answer from, and an authority MUST accept a request only when its own signing principal is listed. A signed delivery to an endpoint that is not a marketplace authority MUST cover `@target-uri` in place of `Market-Audience`.

The receiving authority MUST reserve `(principal, request_id)` with the request's hash, origin and query included, before dispatch, enforce configured clock skew on `created` — on every operation but a time-setting operation mounted under injected time, which "The time-setting operation is exempt from request freshness" governs — and reject changed reuse, missing fields, unsupported protocols, or invalid proofs. An exact reuse of the same canonical request MUST resolve as its route declares under "Each route declares how an exact retry is resolved", and MUST NOT execute a conflicting mutation ([`adversarial-design.md`, "A retry is the same request"](../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)).

Every response an authority returns on an authenticated route MUST use the `arkhai.market-response-signature.v3` profile, covering its status and content digest and, from the request, its method, operation, resource where the request carries one, and request ID. This MUST hold for refusals as well as acknowledgements, and for a refusal raised while authenticating the request as well as one raised after, including a request no route serves, signed over the operation, resource and request ID the request states, whether the authority authenticates in middleware or inside its routes. A request that fails after it was authenticated — a route raising an unexpected error — MUST be answered with a signed 500 carrying a fixed detail that reveals nothing of the error, and the error MUST be logged; on a `RECORDED` route that answer MUST be recorded as the request's outcome, and on a `RERUN` route nothing is recorded. A signed 500 MUST NOT be taken to mean that the request applied nothing: a write may have committed before the error, so its effect is unknown, and a caller MUST learn what applied by reading current state before sending a replacement write under a new request ID wherever the route has a read, as "Each route declares how an exact retry is resolved" provides. A failure of the authority's replay store while it reserves, resolves or concludes a request MUST NOT be answered with that 500: it MUST be answered with a signed 503 whose body code is `admission_unavailable`, which concludes nothing about the request, and a caller so answered MUST retry the same request rather than read state and send a replacement, since an earlier attempt may still be running. A caller MUST verify the proof, body, request binding, and exact expected authority before accepting any of them.

An authority MUST NOT withhold response authentication because trust has not been established. A request carries a request identity when it carries the profile's covered fields `Market-Request-ID` and `Market-Operation`, with `Market-Resource` where it states one. An answer MAY be unauthenticated only when the request carried no request identity, and an authority MUST NOT invent one in order to sign.

A refusal body MUST NOT disclose anything the caller has not already proven it holds. Naming which bound field disagreed is disclosure of the authority's expectation, not of a secret, and is permitted; a refusal MUST NOT list the operations an authority serves.

An authority MUST refuse a request under `arkhai.market-request-signature.v2` as an unsupported protocol. A version 2 request carries no request identity, so that refusal is unauthenticated. Version 2 signed requests and responses retained as evidence MUST remain verifiable.

#### Scenario: Signed body is changed

- **WHEN** a valid proof is replayed with any body, role, principal, operation, resource, audience, request ID, origin, account certificate, or `created` change
- **THEN** authentication fails and no handler, database mutation, or external effect runs

#### Scenario: A read's query is changed in transit

- **WHEN** a buyer signs a listing read for `?limit=50&offset=0&status=open` and an intermediary changes the query to `?limit=50&offset=0&status=closed` before it reaches the registry
- **THEN** the registry refuses it as an invalid proof, and no read runs

#### Scenario: A request signed for another authority

- **WHEN** a request whose `Market-Audience` lists only site A's principals reaches site B
- **THEN** site B refuses it with a signed 421 whose body code is `audience_mismatch`, and no handler runs

#### Scenario: An authority rotates during an overlap

- **WHEN** a caller's expected-authority set holds an authority's old and new principals and the authority signs with either
- **THEN** the request's audience includes the authority and it is accepted

#### Scenario: A request names an operation no route serves

- **WHEN** a request carrying a request identity states an operation for a path or method the authority does not serve
- **THEN** the authority answers a signed 404, or 405 with `Allow`, whose body code is `operation_not_served`, bound over the stated operation, resource and request ID

#### Scenario: An authority authenticating inside its routes receives an unmatched request

- **WHEN** a request carrying a request identity reaches the registry on a path no route serves
- **THEN** the registry answers a signed 404 whose body code is `operation_not_served`, although no route's authentication ran

#### Scenario: A storefront route raises after authentication

- **WHEN** an authenticated request reaches a storefront route that raises an unexpected error
- **THEN** the caller receives a signed 500 with a fixed detail that its typed client verifies, and the error is logged by the storefront

#### Scenario: The replay store fails while a request is admitted

- **WHEN** an authenticated request's exact retry reaches an authority whose replay store refuses or times out while the first attempt still runs
- **THEN** the retry is answered with a signed 503 whose body code is `admission_unavailable`, not the signed 500, and nothing is dispatched

#### Scenario: The route binds another operation

- **WHEN** the route a request reaches derives an operation or resource different from the one the request states
- **THEN** the authority answers a signed 400 whose body code is `operation_mismatch` and names the stated and bound values

#### Scenario: A version 2 request arrives

- **WHEN** a request signed under `arkhai.market-request-signature.v2` reaches an authority
- **THEN** it is refused with an unauthenticated 400 whose body code is `unsupported_protocol` and lists `arkhai.market-request-signature.v3`, since the request carries none of the version 3 fields a signed answer binds
- **AND** no request identity is invented to sign it

#### Scenario: A request under an unknown profile carries the version 3 fields

- **WHEN** a request whose signature names a profile the authority does not accept carries `Market-Request-ID`, `Market-Operation` and `Market-Resource`
- **THEN** it is refused with a signed 400 whose body code is `unsupported_protocol`, bound over those stated fields

#### Scenario: A request for an operation with no target states a resource

- **WHEN** a request for `listing.publish` reaches the registry carrying `Market-Resource: listings`
- **THEN** the registry answers a signed 400 whose body code is `operation_mismatch`, and no handler runs

#### Scenario: A request signs its parameters in another order

- **WHEN** a request whose signature verifies under RFC 9421 lists its signature parameters as `keyid`, `created`, `tag`
- **THEN** the authority refuses it as malformed before dispatch

#### Scenario: Version 2 evidence is verified

- **WHEN** a retained version 2 signed response is verified as evidence
- **THEN** its proof, body hash, request identity and authority principal verify as they did when it was captured

#### Scenario: Exact retry follows uncertain acknowledgement

- **WHEN** a client repeats the exact request with the same principal, request ID and origin after losing the response
- **THEN** the authority resolves it as the route declares — running a `RERUN` route again or answering a `RECORDED` route's outcome — without executing a conflicting mutation

#### Scenario: A credential-capable route is retried after delivery ends

- **WHEN** a buyer repeats an exact request to a credential-capable compute route after the deal's end was admitted
- **THEN** the route runs its read again and refuses disclosure with a response-authenticated refusal
- **AND** the request's reservation stays in force and no earlier response body is returned

#### Scenario: A credential-capable outcome is recorded

- **WHEN** a credential-capable route returns access material
- **THEN** no response body is recorded for it, since the route is declared `RERUN`, and the reservation holds only the request's hash and expiry

#### Scenario: An authority returns a mutation acknowledgement

- **WHEN** an authority returns a mutation response for an authenticated request
- **THEN** the caller accepts it only after the status, the request binding, exact authority principal, `created`, body digest, and response proof verify

#### Scenario: An authenticated route refuses a caller

- **WHEN** an authority refuses a request on an authenticated route, whether the refusal is raised while authenticating it or after
- **THEN** the refusal carries response authentication bound to the route's operation and resource, the caller's request identity, the refusal status, and the refusal body, and the caller reads the refusal after verifying it

#### Scenario: A refusal cannot be bound to a caller

- **WHEN** a request carries no request identity
- **THEN** the refusal is returned unauthenticated rather than signed against an invented identity

#### Scenario: A valid but unexpected authority signs a response

- **WHEN** another valid principal signs the same response body
- **THEN** verification fails because route and configuration context select a different expected authority

#### Scenario: A supported proof scheme is verified

- **WHEN** the verifier checks an Ed25519 or EIP-191 request or response proof
- **THEN** verification completes locally without a chain node, RPC endpoint, or external identity service

#### Scenario: A request arrives outside the skew

- **WHEN** a signed request on any operation but a time-setting one reaches an authority with a `created` outside its configured skew, or a `Market-Request-Origin` later than its instant plus the skew
- **THEN** it is refused for timestamp skew before dispatch

#### Scenario: A signed webhook delivery is replayed to another receiver

- **WHEN** a signed delivery covering one endpoint's `@target-uri` is sent to a different endpoint
- **THEN** the receiver's verification fails because the covered target is not its own

#### Scenario: A request carries an account certificate

- **WHEN** a buyer whose profile is bound to an account signs a request to a registry and covers `Market-Account` after `market-request-origin` and before `content-digest`
- **THEN** the request verifies under the covered list with the account, and an intermediary replacing the `Market-Account` value makes its signature fail so that nothing runs

#### Scenario: An account certificate is placed outside the profile's order

- **WHEN** a request covers `market-account` after `content-digest`
- **THEN** the authority refuses it as malformed before dispatch

#### Scenario: A public operation's request carries an account certificate

- **WHEN** a request for the registry descriptor, a public operation, carries `Market-Account`
- **THEN** the registry answers a signed 400 refusing it as malformed

### Requirement: Durable local buyer profiles separate metadata from credentials

A buyer profile store MUST use the versioned XDG JSON schema, at version 2, and stable random profile UUIDs. Each named profile records one primary canonical principal, complete retained principal history, redacted credential references, lifecycle state, selection state, per-authority opaque payer bindings, and, for a profile written by account login, its account binding: the issuer, the account subject, and a session credential reference through the profile's provider, or `null` when no session is live. A profile login never wrote MUST carry no account binding, and an account binding MUST always carry all three members. Credential values and provider resources MUST NOT enter profile metadata.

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

#### Scenario: An account binding lacks its session member

- **WHEN** a version 2 store holds a profile whose account binding carries an issuer and a subject but no `session` member
- **THEN** the store is refused as malformed, and the last valid store is unchanged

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

### Requirement: Profile rotation retains recoverable principals

Rotation MUST verify current and replacement signer proofs over the same bounded intent, promote the replacement for new runs, and retain the predecessor while a recoverable run or opaque authority binding needs it. Retirement or deletion MUST reject blockers atomically. An opaque authority binding is local metadata and MUST NOT contain provider identifiers or authorize marketplace actions. Arkhai `payer_account` is explicit domain payment input and MUST NOT be inferred from the profile principal or such a binding. Rotation MUST refuse a profile bound to an account, whose key is the one the account service binds in every certificate for that account.

#### Scenario: An old run resumes after rotation

- **WHEN** a version-3 run records the predecessor principal and stable profile UUID
- **THEN** recovery resolves that exact retained credential even if another profile or replacement principal is currently selected

#### Scenario: An account-bound profile is rotated

- **WHEN** a buyer runs `market profile rotate` on a profile bound to an account
- **THEN** the command refuses, naming the account binding, and the profile, its key and its history are unchanged

### Requirement: A signed message retained as evidence verifies offline as a record

A party that keeps, as evidence, a version 3 signed request bound to an authority by `Market-Audience`, or the signed response that answers one, MUST keep it as the exact body bytes and a record of the message's signed values, carrying no header: for a request, `protocol` (the signature's tag), `principal` (the complete principal as one string), `role`, `method`, `query` (the covered `@query` value, `?` where the request had no query), `operation`, `resource` exactly when the request carried one, `request_id`, `timestamp` (the signature's `created`), `origin`, `audience` (each member a complete principal as one string), `account` (the covered `Market-Account` value) exactly when the request carried one, and `proof` (the signature value); for a response, `protocol`, `principal`, `status`, `timestamp`, `proof`, and the method, operation, resource where present, and request ID of the request it answers. The record MUST NOT keep a digest, which a verifier computes from the body. The identity capability MUST verify a request record and a response record from the record, the body and the principals trusted for it, rebuilding the signature base, checking the proof under the principal's scheme and the principal against the trusted set, and MUST apply no freshness and no audience membership. Request verification MUST check an expected role the caller gives; a version 3 response signs no role, so response verification MUST take none and binds the response's signer by the exact trusted principals alone, and MUST NOT check the role a version 2 response envelope signs. It MUST verify a version 2 record through the same operation, selecting the verifier by the record's `protocol`. A signed delivery covering `@target-uri` in place of `Market-Audience` is outside this requirement: the change that first keeps one as evidence defines its record.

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

#### Scenario: A request carrying an account certificate is verified as evidence

- **WHEN** a party verifies the retained record of a request that carried `Market-Account`, its `account` value kept
- **THEN** the signature base is rebuilt with the account certificate and the record verifies, and the same record without `account` fails
