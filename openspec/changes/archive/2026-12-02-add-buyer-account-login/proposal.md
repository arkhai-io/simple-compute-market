# Add buyer account login

## Why

A buyer's marketplace identity is a key pair, held through a buyer profile. A person
signing up for the marketplace knows an email login, not a key file, and a registry that
admits writes only openly or by an operator-issued key has no way to admit the people who
sign up without its operator issuing each a key.

Buyers do not run a service of their own, so the marketplace relies on a service that
signs a person up, holds their Arkhai account, and vouches that a key belongs to it: the
**account service**. It is outside this repository. This change gives the repository's
buyer CLI a login to it, lets every authority authenticate the account a key belongs to,
and lets the registry grant writes to authenticated accounts, without any authority
storing a copy of the service's users or calling it on every request.

Goal 9's RFQs need both (`add-buyer-compute-rfqs`), and every buyer command benefits from
the login.

## What Changes

- **`market login` signs a person in to the account service** with standard OAuth flows —
  the authorization code grant with PKCE over a loopback redirect, or the device
  authorization grant — against the issuer the CLI is configured with, over verified TLS
  only (design D1).
- **The account service holds the account's one key for now and writes it back** to the
  CLI through an exchange this change defines as the account service's obligations; the
  CLI reconciles it with the certificate and keeps it as an ordinary profile key; this
  custody is stated as the design's limit until a later change moves to keys each device
  holds (D2).
- **The account certificate** is a JWT access token for the market, carrying the account
  as `sub` and bound to the account key by `cnf.jkt`, refreshed through the login session,
  and accepted only while its expiry lies within the verifier's bound of its own instant
  (D3, D8).
- **Who signed is authenticated apart from what a signer may do.** The certificate travels
  in `Market-Account`, a field the version 3 request signature covers, on any request to
  any authority; the shared admission core verifies it against the authority's pinned
  issuers or refuses the request, and an authority trusting no issuer refuses every
  certificate (D5, D7). A retry re-signs with the current certificate (D16).
- **Each registry write route's policy grants to write keys and authenticated accounts**
  under one fixed rule with no admission mode: listing writes keep needing a write key
  when gated, and a route that grants to accounts admits a gated write by either (D4).
  The registry declares the issuers it trusts and its write gate in its descriptor (D6).
- **The CLI attaches its certificate wherever a registry trusts its issuer**, best effort:
  when it cannot obtain a fresh one it signs without it and explains any refusal (D8).
- **Login writes an account-bound profile** and never replaces another profile's key; the
  credential providers gain a `store` operation for what login delivers, `market logout`
  revokes the session before deleting it, or with `--local` ends it on this machine
  alone, and the profile store migrates forward to version 2 (D9).
- **A double of the account service** sits beside the lane doubles and mirrors the
  contract this repository publishes for it (D12).
- **This change proves account authentication and the write rule;
  `add-buyer-compute-rfqs` proves their use** on its RFQ routes and owns Goal 9's posting
  lane (D14).
- **Standards wherever one exists**: the OAuth flows, the JWT and JWK formats and HTTP
  Message Signatures are published standards implemented with existing libraries; the
  writeback exchange, `Market-Account` and the two refusal codes are this design's own
  (D13).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `marketplace-identity`: account login over verified TLS, the writeback exchange as the
  account service's obligations, key writeback into a buyer profile, the providers'
  `store` operation, the profile store's version 2, the account certificate and its
  verification, `Market-Account` in the version 3 profile, account authentication in the
  admission core at every authority, and the evidence record's `account`.
- `registry-discovery`: write admission by write keys and authenticated accounts, the
  account-issuer configuration, and the descriptor's `accountIssuers` and
  `writeAdmission`.

## Dependencies and Related Changes

- Builds on `add-persistent-buyer-profiles` (profiles and credential providers), whose
  code is on the branch this change lands on.
- `add-buyer-compute-rfqs` depends on it, declares its RFQ write routes as granting to
  accounts, and owns the account-admission lane.
- `deny-banned-buyer-accounts` follows it and places its deny in front of the write rule,
  keyed on the authenticated account; since an account can leave its certificate off and
  holds exactly one key, it denies that principal too.

## Permanent documentation impact

- [x] The repository's architecture document
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: the CLI's OAuth login, its TLS rule and its configuration to `marketplace-identity`
  (spec and `configuration.md`) and `docs/buyer-quickstart.md`.
- D2: the account service's custody, what it is relied on for, the stated limit and the
  writeback exchange as the account service's obligations to `marketplace-identity`'s
  spec and `architecture.md`; the limit as an open gap of Goal 9 in
  `docs/development/ROADMAP.md`.
- D3: the account certificate and its verification to `marketplace-identity`'s spec and
  `architecture.md`.
- D4: the fixed write rule and its table to `registry-discovery`'s spec and
  `architecture.md`; sellers authenticated by account to `docs/development/ROADMAP.md`,
  under the role and enterprise goal.
- D5: pinned issuer keys and their rotation by overlap to `registry-discovery`'s
  `configuration.md` and `docs/operator-handbook.md`.
- D6: the descriptor's `accountIssuers` and `writeAdmission` to `registry-discovery`'s
  spec.
- D7: `Market-Account`, account authentication in the admission core, its refusal and the
  evidence record to `marketplace-identity`'s spec and `architecture.md`.
- D8: lifetime, refresh, best-effort attachment and the checker's clock to
  `marketplace-identity`'s spec and `architecture.md`.
- D9: login, logout, the providers' `store` and the profile store's version 2 to
  `marketplace-identity`'s spec and `docs/buyer-quickstart.md`.
- D10: the uncovered write key, as a stated limit, to `registry-discovery`'s
  `architecture.md`.
- D11: the registry's `REGISTRY_ACCOUNT_ISSUERS` to `registry-discovery`'s
  `configuration.md` and `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- D12: the account double to `docs/development/TESTING.md` and
  `docs/guidance/repository/lane-doubles.md`.
- D13: which surfaces are standards and which are the market's own to
  `marketplace-identity`'s `architecture.md`.
- D14: no permanent destination — it divides proof between this change and
  `add-buyer-compute-rfqs`, which the tests themselves then record.
- D15: the account service, the Arkhai account and the account certificate to
  `docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities".
- D16: the request hash leaving the account out, and a retry re-signed with the current
  certificate, to `marketplace-identity`'s spec.
- The owner's principle that who signed is authenticated apart from what a signer may do,
  and that authenticating who signed is specific to no route and no service, to
  `docs/guidance/engineering/messaging.md`, and its application here — account
  authentication in the admission core, grants in each route — to
  `docs/development/ARCHITECTURE.md`, "Marketplace identity".
- The owner's principle that before 1.0.0 no interface owes backward compatibility and
  state owes roll-forward migration only, to `docs/guidance/repository/package-versions.md`.
