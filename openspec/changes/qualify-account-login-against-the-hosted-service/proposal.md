# Qualify account login against the hosted account service

## Why

`add-buyer-account-login` closed out against the account service's double. Its Q1,
qualification against the hosted account service, was left blocked on that service
existing, and no change owns it: the change index's row and Goal 9's "Done when" in
[`ROADMAP.md`](../../../docs/development/ROADMAP.md) both record it only as blocked. The
lane's `e2e_account_login` proves the CLI against a double that mirrors the published
contract. It cannot prove that the hosted service keeps that contract, that a registry
pinning the hosted issuer admits its certificates, or that the account the CLI signs in
to is the same account, with the same one key, that the account's other clients sign
with.

Two paths stay unproven at system level. The double does not rotate refresh tokens, so
the CLI storing a rotated token at its session reference is proven at unit level only
(`add-buyer-account-login`, "Implementation notes"). And the account service holds each
account's one key, so a hosted web client of the same account signs through the
service's custody rather than holding the key. That the CLI's written-back key and the
custodial signatures verify as one principal, under one account, at the market's
authorities, rests on no observation.

The owner's direction: the goal's MVP does not proceed until live evidence shows the
CLI's login, the hosted account service and a hosted web client of the same account
working together. `add-buyer-compute-rfqs` builds its account-granted writes on this
login, so it waits on this change.

## What Changes

- **An external-topology account login scenario.** A live verification scenario in the
  form [`TESTING.md`, "Live verification"](../../../docs/development/TESTING.md#live-verification)
  describes extends `e2e_account_login`'s stages against a configured hosted account
  service and a registry whose account issuers pin that service's issuer key. The
  observations below run through the same CLI and assertions as the lane twin. Where the
  lane gives the double an input through its controls, the scenario gives the hosted
  service that input through a real sign-in of a dedicated test account.
- **Observations the scenario owes:**
  - **Metadata and TLS.** The configured issuer's metadata states that issuer exactly.
    Every endpoint it names, writeback included, is `https` and verifies against the
    system roots, with no `[Account] ca_bundle_path`.
  - **Login.** `market login --device` obtains its tokens. The written-back key lands in
    an account-bound profile, and its `sub` and thumbprint reconcile with the market
    certificate's `sub` and `cnf.jkt`.
  - **Certificate admission.** A signed read at the registry carries the certificate and
    is admitted as the account. The same read carrying the certificate with its
    signature broken is refused with `account_certificate_refused`.
  - **Refresh rotation.** A refresh after the hosted service rotates the refresh token
    stores the new token at the session reference, and the next refresh succeeds with
    it. The superseded token presented after the service's reuse grace is refused.
  - **Logout.** `market logout` revokes the session at the issuer, and the revoked
    refresh token is refused afterwards.
  - **One account across clients.** The test account is also signed up and used through
    a hosted web client that signs through the account service's custody. A version 3
    request that client signs for the account is admitted at a market authority under
    the same principal as the CLI's written-back key. Both requests' account
    certificates name the same `sub`.
- **Candidate binding and evidence.** The scenario runs against a loaded release
  candidate deployed to the development environment, as the other live verification
  scenarios do. Its summary is committed as an attachment, naming each hosted build
  outside this repository by an opaque label, and is labelled live evidence. An
  observation whose topology input is missing is a blocked skip naming the requirement,
  and unproven.
- **Topology requirements, built outside this repository.** A hosted account service at
  an `https` issuer in the development environment. Its issuer key pinned in the
  development registry's account issuers. The registry's descriptor listing that issuer.
  A dedicated test account that a scenario can sign in to without a person. A hosted web
  client of that account speaking the version 3 profile to the market's authorities.
  This repository states what the scenario needs; the deployment builds it.
- **Roadmap and index.** Goal 9's "Done when" and the index's MVP note name this change
  as the qualification the MVP waits on, in place of "blocked on that service".

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `test-compatibility`: the account login's external-topology scenario and its
  observations, if the design places them there.

Deltas wait for the design.

## Questions for design

- How the scenario approves the device code against the real sign-in without a browser
  or a person. The options: a test account the identity provider signs in through an
  API, a development-only approval route at the account service, or an operator step
  that makes the observation's input outside the run.
- Whether the authorization code grant's browser step is observed live, or stays proven
  in process against the double.
- How the web client's request is observed: which authority receives it, and whether the
  authority's retained version 3 evidence record or the client's own report establishes
  the principal and the certificate's `sub`.
- Whether the scenario also observes the registry's refusal of a certificate from an
  issuer it does not pin, against the live issuer.
- How the test account's state is reset between runs, given that the service holds the
  account's one key and must not rotate it.

## Impact

- **e2e harness:** a new live verification module beside `e2e_account_login`. Its
  settings read the hosted issuer, the test account's credentials from a secret profile,
  and the authority the web client's request reaches.
- **Docs:** `TESTING.md`'s live verification section, Goal 9 in `ROADMAP.md`, and the
  change index.
- **Dependencies outside this repository:** the hosted account service and the hosted
  web client reaching the development environment, and the deployment's topology for
  them. Until they exist, the change can be designed and its scenario built, but not
  run.
