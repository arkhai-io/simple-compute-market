## Why

A compute seller needs to connect a VM or bare-metal storefront directly from the CLI, without a marketplace application or staff handing out credentials. The original storefront must receive only the access its seller approved.

## What Changes

- SCM provides an independent seller connection service. The seller consents to the exact scope — the short-lived code, storefront identity, requested registries, requested permissions and any replacement — at the account service, through its existing login; the account service owns that consent.
- Publish a versioned, signed connection contract, with examples and refusal vectors the producer's own tests hold, for the CLI. The consent is a short approval bounding the original issuance and delivery, and a standing record for withdrawal; the wire is signed by a dedicated connection-consent signer and a separate dedicated transfer signer, and the paid grant reaches the service only in a signed delivery request from the account service to one preconfigured endpoint, bound to the storefront's complete principal and the full client-key digest, and a lost delivery is never re-minted automatically; the delivery's three routes — the delivery, its bound secretless status and an exact, one-way fence — and the per-direction roles are part of the wire. A failed attempt closes only on the account service's confirmation for the exact key. Acknowledgements and ends are reported to the account service, which orders them against a withdrawal, and a replaced connection is retired only once it has recorded the replacement's verification. An operator can switch the service off, which begins nothing new and still ends what it holds. Preserve direct installation, explicit rejection, one all-or-nothing redemption by the original proven client, bounded recovery of that same outcome, verification, replacement and disconnect.
- Discovery is one offline-signed, versioned, expiring seller-services document under dedicated trust, pinned by configuration, rotated by controlled overlap.
- Mint a dedicated registry write key per registry through a narrowly scoped registry issuer principal. Only paid connections receive the account service's restricted Payments and Mediation grant, and payout status is Arkhai payments' signed read-only answer, relayed verbatim by the account service, which holds the readiness key, and verified by this service, which uses it only while trusted evidence of both clocks proves it current. Publication and payment readiness stay separate authorities.

## Capabilities

### New Capabilities

- `storefront-connection-service`: independent seller connection under the account service's consent, and delivery of restricted credentials to the authenticated storefront.

### Modified Capabilities

- `marketplace-identity`: the account service's consent and paid-grant obligations and their producer vectors are written there as SCM's publication, and the signing-credential file requirement names the connection service. No change to the buyer certificate, the account key, a buyer login or BFF grant, registry administrator authority or storefront publishing policy is requested.

## Non-goals

CLI implementation, new account login, marketplace web application changes, automatic publication, enabling paid acceptance, broad account, payment or registry access, signer binding of write keys, real credentials, releases and production activation remain outside this change. The account service's consent and restricted grant, Arkhai payments' signed readiness and the registry's issuer principal are their owners' changes.

## Acceptance

Demonstrate consent-bound issuance, signer and client proof, denial and expiry, replay rejection, all-or-nothing delivery, no duplicate issuance after lost replies, consent lapse or restarts, secure installation acknowledgement, cleanup, delayed revocation, seller isolation and replacement without loss of a working connection. Verify signed discovery and service responses against producer-owned fixtures. A paid connection must fail closed on unknown eligibility, and on clock evidence that is missing, stale, uncertain or contradictory, while introductions stay available.

## Dependencies

External reviewed-publication gates, coordinated outside this change: the account service's own reviewed publication of an implementation of the consent and restricted paid-grant wire that SCM owns and publishes as round 1, alone; Arkhai payments' signed read-only payout readiness; and a reviewed, independently evidenced bound on the error of its signed read instant, owned by the producer outside this change; the registry issuance recovery of `recover-registry-key-issuance`; and the scoped registry issuer principal of `admit-registry-key-issuers`. Coordinate with the independent compute storefront CLI, whose second round waits for this change's reviewed publication. Do not couple design progress to an unfinished issuer or consumer implementation. Paid setup is a required outcome: this change also owns the qualification of its own source of clock uncertainty, without which it composes no paid readiness, accepts no paid start and does not close; introductions stay available in deployment.

## New paths

The paths this change creates:

- `domains/compute/storefront-connection-service/`
- `kit/identity/src/market_identity/storefront_connection_consent.py`
- `kit/identity/src/market_identity/fixtures/storefront_connection_consent/`
- `kit/identity/tests/unit/build_connection_vectors.py`
- `helm/charts/storefront-connection-service/`
- `compose/storefront-connection.yml`

## Impact

The new service owns its public protocol and operational state. The independent CLI consumes the reviewed publication. Privileged actions remain at their owners. Reuse existing authority contracts and identify missing ones before relying on them.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [x] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

Provisional destinations, for planning and review to confirm:

- D1: the account service's consent as the only approval, to the `storefront-connection-service` specification and its companion; the consent and paid-grant wire as the account service's obligations, to `marketplace-identity`; the account service's added obligation, to `docs/development/ARCHITECTURE.md`'s authority boundaries.
- D2: the restricted paid grant and its permission set, the attempt's custody status and its fence, to the `storefront-connection-service` specification and its companion; the mint, the order a first grant is judged in, its prerequisite, the account's paid hold and what clears it, the delivery, key state and revocation rule as the account service's obligations, to `marketplace-identity`.
- D3: payout readiness as Arkhai payments' signed answer, failing closed, the clock evidence, bounded wait and later-negative order its use needs, to the `storefront-connection-service` specification and its companion; the producer's read-instant bound, the deadline and the evidence source's settings, to the `configuration.md` beside it; how the two qualifications are kept current, and the holder's duties on a withdrawn activation record (removal, verification of every instance with none in flight, confirmation, never restoring it), to the operator handbook; the account service's verbatim relay, to `marketplace-identity`.
- D4: minting through the scoped registry issuer principal and its caller rules, to the `storefront-connection-service` specification and its companion.
- D5: the seller-services document, its offline trust, sequence, expiry and overlap rotation, and its scope against TUF, to the `storefront-connection-service` specification, its companion and a `configuration.md` beside it; the signing procedure, to the operator handbook.
- D6: no permanent destination — the order of work with the prerequisites is temporary sequencing.
- D7: the six storefront routes and the three delivery routes, their admission, answers and refusals, to the `storefront-connection-service` specification.
- D8: one all-or-nothing redemption and issuance recovery, to the `storefront-connection-service` specification and its companion.
- D9: the ten-minute sealed delivery as delivery, not custody, to the `storefront-connection-service` specification.
- D10: replacement, disconnect, delayed revocation and isolation, to the `storefront-connection-service` specification.
- D11: the bounds and kept records, to the `storefront-connection-service` specification.
- D12: connecting never publishes and dedicated is not bound, to the `storefront-connection-service` specification.
- D13: the producer publication and its vectors, to the `storefront-connection-service` companion.
- D14: the signing-credential exception naming the connection service, to the `AGENTS.md` exception row and `marketplace-identity`; the service, its database and chart, to `docs/development/ARCHITECTURE.md`'s runtime service map and `docs/development/DEPLOYMENT_AND_CONFIG.md`; compatibility against the last release is this change's reasoning.
- D15: the service's doubles and test levels, to the capability's `testing.md` and `docs/development/TESTING.md`.
- D16: no permanent destination — the implementation cadence is temporary sequencing.
- D17: the reports, the ends and retirement after the account service's record, to the `storefront-connection-service` specification and its companion; the account service's ordering of them, the end by custody status and the first recorded cause, to `marketplace-identity`; which of the two is the authority for installation and for the standing record, to `docs/development/ARCHITECTURE.md`'s authority boundaries.
- D18: what the switched-off service refuses and still serves, to the `storefront-connection-service` specification; its setting, to the `configuration.md` beside it; the procedure, to the operator handbook; what the switched-off account service still serves, to `marketplace-identity`.
- D19: the client-key digest and the display fingerprint, to `marketplace-identity`; the pins and their refusals, to the `storefront-connection-service` specification and its `configuration.md`.
- The responsibility allocation the owner stated — SCM owns the protocols, seller CLI and storefront lifecycle; the account service owns identity, scoped authorization and credential custody and recovery; Arkhai payments owns proceeds; the dispute authority owns cases — to `docs/development/ARCHITECTURE.md`'s authority boundaries.
