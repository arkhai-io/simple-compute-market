# Add buyer account login

## Why

A buyer's marketplace identity is a key pair, held through a buyer profile. A person
signing up for the marketplace knows an email login, not a key file, and a registry that
admits writes only openly or by an operator-issued key has no way to admit the people who
sign up without its operator issuing each a key.

Buyers do not run a service of their own, so the marketplace relies on a service that
signs a person up, holds their Arkhai account, and vouches that a key belongs to it: the
**account service**. It is outside this repository. This change gives the repository's
buyer CLI a login to it and gives the registry a way to admit the keys it vouches for,
without the registry storing a copy of its users or calling it on every request.

Goal 9's RFQs need both (`add-buyer-compute-rfqs`), and every buyer command benefits from
the login.

## What Changes

- **`market login` signs a person in to the account service** with standard OAuth flows —
  the authorization code grant with PKCE over a loopback redirect, or the device
  authorization grant — against the issuer the CLI is configured with (design D1).
- **The account service holds the account's one key for now and writes it back** to the
  CLI, which keeps it as an ordinary profile key; this custody is stated as the design's
  limit until a later change moves to keys each device holds (D2).
- **The account certificate** is a JWT access token for the market, carrying the account
  as `sub` and bound to the account key by `cnf.jkt`, refreshed through the login session
  (D3, D8).
- **The registry admits RFQ writes by a write key or an account certificate** from an
  issuer it trusts, under a fixed rule with no admission mode; listing writes keep needing
  a write key and never accept a certificate (D4). It pins its issuers' keys (D5) and
  declares its write admission in its descriptor (D6).
- **The certificate travels in `Market-Admission`**, a field the version 3 request
  signature covers, and a request kept as evidence keeps it (D7).
- **Login writes an account-bound profile** and never replaces another profile's key; the
  credential providers gain a `store` operation for what login delivers, `market logout`
  revokes the session, and the profile store migrates forward to version 2 (D9).
- **A double of the account service** sits beside the lane doubles and mirrors the
  contract this repository publishes for it (D12).
- **This change proves the admission rule; `add-buyer-compute-rfqs` proves its use** on
  its RFQ routes and owns Goal 9's posting lane (D14).
- **SCM adds no security mechanism of its own**: every flow and format is a standard,
  implemented with existing libraries (D13).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `marketplace-identity`: account login, key writeback into a buyer profile, the
  providers' `store` operation, the profile store's version 2, the account certificate and
  its verification, the `Market-Admission` field and its evidence record.
- `registry-discovery`: write admission by trusted issuers, the issuer configuration, and
  the descriptor's `writeAdmission`.

## Dependencies and Related Changes

- Builds on `add-persistent-buyer-profiles` (profiles and credential providers), whose
  code is on the branch this change lands on.
- `add-buyer-compute-rfqs` depends on it, calls its admission rule on the RFQ write
  routes, and owns the certificate-admission lane.
- `deny-banned-buyer-accounts` follows it and places its deny in front of the admission
  rule, keyed on the certificate's account.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: the CLI's OAuth login and its configuration to `marketplace-identity` (spec and
  `configuration.md`) and `docs/buyer-quickstart.md`.
- D2: the account service's custody, what it is relied on for, and the stated limit to
  `marketplace-identity`'s `architecture.md`; the limit as an open gap of Goal 9 in
  `docs/development/ROADMAP.md`.
- D3: the account certificate and its verification to `marketplace-identity`'s spec and
  `architecture.md`.
- D4: the fixed admission rule to `registry-discovery`'s spec and `architecture.md`;
  sellers admitted by account certificate to `docs/development/ROADMAP.md`, under the role
  and enterprise goal.
- D5: pinned issuer keys and their rotation by overlap to `registry-discovery`'s
  `configuration.md` and `docs/operator-handbook.md`.
- D6: the descriptor's `writeAdmission` to `registry-discovery`'s spec.
- D7: `Market-Admission`, its refusals and its evidence record to `marketplace-identity`'s
  spec and `architecture.md`.
- D8: lifetime, refresh and the checker's clock to `marketplace-identity`'s spec and
  `architecture.md`.
- D9: login, logout, the providers' `store` and the profile store's version 2 to
  `marketplace-identity`'s spec and `docs/buyer-quickstart.md`.
- D10: the uncovered write key, as a stated limit, to `registry-discovery`'s
  `architecture.md`.
- D11: the registry's `REGISTRY_ADMISSION_ISSUERS` to `registry-discovery`'s
  `configuration.md` and `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- D12: the account double to `docs/development/TESTING.md` and
  `docs/guidance/repository/lane-doubles.md`.
- D13: no permanent destination — it constrains how this change is built, and the
  engineering guidance already prefers existing libraries.
- D14: no permanent destination — it divides proof between this change and
  `add-buyer-compute-rfqs`, which the tests themselves then record.
- D15: the account service, the Arkhai account and the account certificate to
  `docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities".
- The owner's principle that before 1.0.0 no interface owes backward compatibility and
  state owes roll-forward migration only, to `docs/guidance/repository/package-versions.md`.
