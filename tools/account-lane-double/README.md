# Account lane double

An HTTPS double of the account service, run in the VM end-to-end lane at
`https://account-double:8443` under the lane CA. It serves the account service
contract the identity specification publishes — standard OAuth 2.0 flows, key
writeback, and account certificates — over fresh in-memory state, and takes which
account signs in, a device code's approval and the end of a refresh token from
controls a scenario calls. It is a lane collaborator: its own code imports the
lane doubles' control contract and the time component and no market package. The
buyer CLI's login tests (`core/buyer`) run its application in process, from its wheel
in the repository wheelhouse. The control contract validates the mediation double's rulings
against the mediation kit, so that kit and the kits it builds on, the identity kit
among them, are in the double's environment, though nothing of the double's calls
them.

## Deviation from its producer

Its producer is the hosted account service, outside this repository, which
consumes it through the contract it publishes. The double mirrors that contract,
as
[`test-doubles.md`, "A double mirrors its producer"](../../docs/guidance/engineering/test-doubles.md#a-double-mirrors-its-producer)
asks: `marketplace-identity`'s requirements, written as the account service's
obligations, and the vectors the identity kit publishes beside them — the account
service vectors
(`kit/identity/src/market_identity/fixtures/account_service/vectors.json`) and the
account certificate vectors (`.../fixtures/account_certificates/vectors.json`),
which the contract holds the hosted account service to as well. The double's
suite holds the double to both. Where the contract leaves the account service a
choice the hosted account service has made, the double makes that service's
choice: a superseded refresh token presented within the reuse grace is refused
and revokes nothing, where the contract would also admit revoking the session.
The length of the hosted service's grace is not the double's: the fixture states
the lane's own, and a live run reads the hosted service's from its topology.

It derives a certificate's `cnf.jkt` with its JOSE library (`joserfc`) itself,
never through the identity kit, so the vectors are met by two implementations.

It holds an account's key as a scenario programs it, and replaces it when a
scenario programs the account again with another key, which an account service
never does (see "What it serves"). Where a hosted account service signs a person
in upstream — an email code, a passkey — the double signs in the programmed
account with no browser, and serves
no page at the device grant's `verification_uri`: a scenario approves a user code
through its control. It enforces no `slow_down` on device polling, since the
lane's injected time does not move between polls.

## What it serves

Its RFC 8414 metadata at `/.well-known/oauth-authorization-server`, naming every
endpoint beneath the issuer over `https`, `arkhai_key_writeback_endpoint` among
them, and S256 PKCE and no client authentication as what it supports. One public
client is registered, `arkhai-market-cli`; a request naming another is refused
`invalid_client` (`invalid_request` at the authorization endpoint).

- `GET /authorize`: the authorization code grant's browser step (RFC 6749 §4.1,
  RFC 7636), answered for the programmed account with a `302` to the loopback
  redirect (RFC 8252 §7.3: `http` to an IP loopback literal, any port) carrying the
  code and the state. A request with no registered client or no loopback redirect
  is refused `400` in place; any other error — no S256 challenge of 43
  characters, another response type, a resource the double does not serve, no
  account programmed (`access_denied`) — goes back to the redirect. A code lasts
  ten minutes and is redeemed once: a failed redemption spends it too, and a code
  presented again revokes the refresh session it was redeemed for (RFC 6749
  §4.1.2). A code verifier not of RFC 7636's form (43 to 128 unreserved
  characters) is `invalid_request`.
- `POST /device_authorization`: the device grant (RFC 8628), its device code
  pending until a control approves its user code, lasting ten minutes, polled at
  five seconds; a poll answers `authorization_pending`, `expired_token`, or the
  tokens once approved.
- `POST /token`: the code, device code and refresh token grants. Each answers an
  access token for the one resource the request names by resource indicator (RFC
  8707) — `urn:arkhai:market`, or the writeback endpoint's URL — or the market's
  when it names none; more than one, or one the grant does not cover, is
  `invalid_target`. A grant covers the resources its authorization request named,
  or both when it named none. Every grant adds a new refresh token, and the
  session's refresh tokens last at most thirty days from the first grant. Only
  the session's current refresh token refreshes, and a refresh supersedes it
  (RFC 9700's rotation). A superseded token is refused `invalid_grant` at any
  time: presented within the fixture's `refresh_reuse_grace_seconds` of the
  refresh that superseded it, the grace's last second included, it changes
  nothing and the current token still refreshes; presented past the grace, it
  revokes the session's refresh token and the writeback tokens issued under it.
  A certificate the session already issued is self-contained and lasts its
  thirty minutes.
  The market's access token is the
  account certificate: an RFC 9068 JWT, `typ` `at+jwt`, `alg` `EdDSA`, signed with
  the fixture's key under its `kid`, carrying `iss`, `sub` (the account),
  `aud` `urn:arkhai:market`, `client_id`, `iat`, `exp` thirty minutes later, `jti`
  and `cnf.jkt`, the RFC 7638 thumbprint of the account's key. A writeback access
  token is opaque and lasts five minutes. Every answer carries
  `Cache-Control: no-store`.
- `GET /writeback`: the account's key, exactly
  `{"format": "arkhai.account-key-writeback.v1", "sub", "key": {kty, crv, x, d}}`
  with `Cache-Control: no-store`, for a bearer token whose resource is the
  writeback endpoint. A query or a body is refused `400`; no bearer token `401`
  with `WWW-Authenticate: Bearer`, naming no error; a token it does not hold, has
  revoked or that has expired `401 invalid_token`; a market certificate
  `403 insufficient_scope`. An empty query (`/writeback?`) is no query: the
  server cannot tell it from none.
- `POST /revoke`: RFC 7009 revocation, answering `200` for any token, one already
  invalid among them. Revoking any refresh token revokes its session with the
  writeback tokens issued under it; a certificate is self-contained and lasts
  its thirty minutes.
- `GET /health`.

An account holds one key. Programmed without one, the account's key derives from
its subject and the public label `arkhai.market account lane double account key
<subject>`, the same on every run; programming a subject the double holds with
another key replaces its key, which an account service never does, and is how a
scenario has an account's key written back differ from the one written back
before.

## Controls and time

The lane doubles' control routes, from `tools/lane-double-controls`, under `/test/`
on the API port and authenticated by the fixture's control token:

- `POST /test/accounts` programs the account that signs in from then on, with its
  key or the derived one, answering its public key; a key whose `x` is not the
  public key of its `d` is refused `422 invalid_request`.
- `POST /test/device-authorizations/{user_code}/approve` approves a pending device
  code for the programmed account: `409 no_account_programmed` with none,
  `404 device_code_not_found` for a user code never issued,
  `409 device_code_not_pending` for one approved already or expired.
- `POST /test/accounts/{subject}/refresh-tokens/expire` and `.../revoke` end
  each live session's current refresh token, answering how many; a superseded
  token refreshes nothing, so it is never counted. Revoking ends the
  writeback tokens issued under them too. An account never programmed is
  `404 account_not_found`.
- Rules (`POST /test/rules`) match an endpoint's `route` — `metadata`,
  `authorize`, `device_authorization`, `token`, `writeback`, `revocation` — and
  take one action: a refusal with an OAuth or bearer error code, answered with its
  status before the endpoint acts, so nothing changes (at the writeback endpoint a
  bearer error carries its `WWW-Authenticate` challenge); *drop after commit*,
  which lets the call act and abandons its answer, such as a revocation that takes
  effect while its caller sees a transport error; or *unavailable* (`match: {}`),
  which abandons every API response, the account service a caller cannot reach. A
  revocation that fails is a refusal on `revocation`, `503
  temporarily_unavailable`, or the double unavailable.
- The time control and status, which reports the time and no contract resource:
  the double installs none of the identity kit's.

The double reads one time source, the time component's
([`tools/injected-time`](../injected-time/README.md)), installed from
`ACCOUNT_LANE_DOUBLE_TIME_SOURCE`: `"wall"` by default, `"injected"` in a lane
whose every party shares one time the scenario sets, so its certificates are dated
by the lane's time, which the lane's registries check them against. Under injected
time the instant holds until `POST /test/time` sets it forward. The fixture's
`refresh_reuse_grace_seconds` sets how many seconds of this same time, from the
refresh that superseded a token, the token's reuse revokes nothing; the token is
refused either way.

## Fixtures

`fixtures/service.toml` holds, as public development values never for a public
network: the issuer `https://account-double:8443`, the client `arkhai-market-cli`,
the certificate signing key's seed with the key it yields (`kid`
`lane-2026-12-a`), which a lane's registry pins and which the double checks
against the seed at start, and the control token.

## Running it

The image (`make build-account-lane-double` in `tools/`, or the root's
`make build-tools`) carries the fixture, the lane CA and its `account-double` leaf,
and the leaf key its build generates. Outside the image,
`ACCOUNT_LANE_DOUBLE_FIXTURES`, `ACCOUNT_LANE_DOUBLE_TLS` (a directory holding
`double.pem` and `double.key.pem`), `ACCOUNT_LANE_DOUBLE_HOST` and
`ACCOUNT_LANE_DOUBLE_PORT` say where to find them; then
`python -m account_lane_double`.

`make test` type-checks the package and runs the unit and application integration
suite: the service's request rules on the service itself; Authlib's OAuth 2.0
client driving the code grant, refresh and revocation against the app in process,
the device grant and writeback sent as raw HTTP, the controls through their typed
client, the certificates verified by the identity kit's verifier and the answers
held to its published vectors; and the transport faults under uvicorn on
loopback. No test runs the HTTPS entry point (`python -m account_lane_double`);
the image's health check does. From the
repository root, `make test-account-lane-double` runs it, as part of `make test`
and the Tests workflow's matrix.
