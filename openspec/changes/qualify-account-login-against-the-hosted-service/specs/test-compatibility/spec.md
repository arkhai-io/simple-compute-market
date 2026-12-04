## MODIFIED Requirements

### Requirement: A run uses one time source throughout

A run MUST be injected or wall time throughout, and the session fixture MUST read the status of every party the run's profile names and fail naming a mix. Each Compose lane's profile MUST name every party the lane runs; the local Helm release's MUST name its storefront, provisioning service and registry, each credential named by the setting of the run's secrets profile that holds it. External-topology runs and runs against the local Helm release MUST run on wall time. There the lane-time helper MUST reach an instant only by waiting within a bound, and only when the Agreement fixes the instant or the scenario derives it from an authority's signed record of the effect of the scenario's own request. A stage needing any other instant MUST be a blocked skip naming the wall-time target, or naming that the run has no lane time where its profile names none. Shared stages MUST reach instants only through that helper.

#### Scenario: A time-driven module against a hosted target

- **WHEN** a module that sets lane time to a funding boundary neither fixed by the Agreement nor derived from the authority's signed answer to its own request runs against hosted authorities
- **THEN** its stage is a blocked skip naming the wall-time target, never a wait

#### Scenario: The issuer records the instant from which the reuse grace runs

- **WHEN** a hosted account service rotates a session's refresh token with a signed certificate and the scenario verifies its issue instant against the pinned issuer
- **THEN** the wall-time helper can wait within a bound until the instant derived from that issue instant, the configured reuse grace, and the configured bound by which the issuer's clock may trail the runner's

#### Scenario: A service in the local Helm release runs injected time

- **WHEN** the local Helm release's validation runs its scenarios and its storefront, provisioning service or registry reports injected time
- **THEN** the session fixture fails naming that service, before any scenario runs

## ADDED Requirements

### Requirement: The account login runs in the VM lane against the account double

The VM lane MUST run `e2e_account_login` against the account double, whose refresh token grant MUST rotate the refresh token and refuse a superseded token with `invalid_grant` at any time, revoking nothing when it is presented within a reuse grace its configuration states, an instant at the grace's end included, and revoking the session's refresh token and writeback tokens when it is presented past that grace, as the hosted account service does. The scenario MUST log a buyer in by the authorization code grant, its browser step taken by a harness command the `BROWSER` environment variable names, which follows the authorization endpoint's redirects to the CLI's loopback listener. On that login's session it MUST refresh through the CLI's certificate source, show the new refresh token stored and the next refresh succeed, and, once lane time passes the `iat` of the certificate the rotating refresh issued plus the grace and the clock bound the lane's profile states, show the superseded token refused `invalid_grant` and then the session's current refresh token, read from the profile, refused `invalid_grant`, the session revoked; the superseded token MUST be presented first. It MUST then log the same account in again by the device grant, opening a fresh session, approving its user code through the double's control in a stage of the lane's alone. After each login it MUST hold the account-bound profile and the actual sign-in grant certificate, read from the owner-only cache that login populated, to the assertion it shares with the live verification of the account login: the profile bound to the issuer and the account, its key reconciling with the certificate's `sub` and `cnf.jkt`, the certificate's claims, and the certificate verifying against the issuer entry the lane's registries pin. It MUST make signed reads at the lane's registry carrying the certificate, one with the cached certificate's signature broken refused with `account_certificate_refused`. It MUST then run `market logout` on the device-grant login's session, which no superseded-token probe has touched, and show the revoked refresh token refused through the CLI's own client. The rotation, logout and login stages MUST be the stages the live verification runs, sharing their bodies.

#### Scenario: The lane logs in by both grants

- **WHEN** the VM lane runs `e2e_account_login`
- **THEN** the code-grant login creates the account-bound profile, the device-grant login of the same account replaces the session's refresh token while preserving the profile metadata and key, and each passes the shared login assertion with its own sign-in grant certificate

#### Scenario: The lane rotates on one session and logs out on another

- **WHEN** the scenario refreshes on the code-grant login's session, refreshes again, passes the grace on lane time and presents the superseded token, then logs in by the device grant and logs out
- **THEN** the second refresh succeeds with the rotated token, the superseded token is refused `invalid_grant` and so is the session's current token, and after logout the device-grant session's revoked token is refused

#### Scenario: A second refresh presents the superseded token

- **WHEN** the scenario's second refresh presents the token the first refresh superseded rather than the stored replacement
- **THEN** the account double refuses it with `invalid_grant` and the rotation stage fails

### Requirement: The account login is verified live against a prepared topology

`e2e_account_login_live` MUST extend `e2e_account_login` in the live verification form against a hosted account service, on wall time, in no lane, run by a deployment through `make -C e2e-tests test-module`. It MUST make five observations. Four MUST run through the stages it shares with its lane twin, in the twin's order: the code-grant login and the device-grant login, each passing the shared login assertion with the actual sign-in grant certificate's `sub` the topology's test account and the buyer's `[Account]` naming no CA bundle; rotation on the code-grant login's session, a refresh storing a new token, the next refresh succeeding, and, once the reuse grace and the clock bound the topology states have passed after the `iat` of the certificate the rotating refresh issued, reached as an instant the issuer recorded, the superseded token refused `invalid_grant` and then the session's current token refused `invalid_grant`, the session revoked; and logout on the device-grant login's session, the revoked token refused. The fifth, the web client, has no lane twin and MUST be a stage of the live module alone: from a file the topology names holding a version 3 request the hosted web client signed for the test account and the market authority's signed answer, which the topology attests is the answer to that request, the request verifying offline under exactly the CLI's written-back principal with role `buyer` and no `account`, and the answer verifying under exactly the authority the run names, among the request's audience, with a 2xx status and the request's request ID. It MUST run no registry stage. It MUST NOT approve a login itself: a login the topology's approval policy does not approve within the run's bound MUST be a blocked skip naming that policy. A missing provenance setting or web-client evidence file MUST be a blocked skip naming it, and a missing required setting MUST fail the module naming it. Its topology requirements MUST be stated in prose beside its description in `e2e-tests/README.md`, naming no infrastructure: the approval policy for the test client by both grants, the issuer entry the deployment's registries pin, the test account, the reuse grace, how far the account service's clock may trail the runner's, the web client's evidence file, the authority it addresses and the pairing of its answer with its request, and one SCM revision across the deployed services, the CLI under test and the web client's corpus. Its evidence MUST be labelled live with the source revision, the target's alias and opaque labels of the account service's and the web client's builds.

#### Scenario: The hosted service answers as the double did

- **WHEN** the live module logs in by both grants, rotates, logs out and verifies the web client's records against a topology meeting its requirements, every account-service output agrees with the shared assertions, and the web client's records pass the live module's own checks
- **THEN** each of the five observations is made, and no registry stage runs

#### Scenario: The hosted certificate differs from the expectation

- **WHEN** the hosted account service issues a certificate whose `exp` lies other than 1800 seconds after its `iat`, or that no key of the pinned issuer entry verifies
- **THEN** the login observation fails naming the field and both values

#### Scenario: The hosted service does not revoke on reuse

- **WHEN** the live module presents the superseded refresh token past the reuse grace and the hosted account service then accepts the session's current token
- **THEN** the rotation observation fails, naming the session as not revoked

#### Scenario: The topology approves no login

- **WHEN** no approval policy approves the test client's device authorization within the run's bound
- **THEN** the device-grant login is a blocked skip naming the approval policy, and its observation is unproven

#### Scenario: The web client's request was signed by another key

- **WHEN** the web client's request record verifies only under a principal other than the CLI's written-back key, or carries an `account`
- **THEN** the web client observation fails
