# Design: add-buyer-account-login

## Context

The buyer CLI signs with the selected buyer profile's key, resolved through an OS
keyring, a strict owner-readable file, or an environment reference
([marketplace identity](../../../docs/development/ARCHITECTURE.md#marketplace-identity)).
A profile is created by generating or importing a key
(`core/buyer/src/core_buyer/profile_service.py`), and its credential providers can
generate, load and delete a key but not store one handed to them
(`kit/identity/src/market_identity/credentials.py`).

Every registry write is signed by its caller's principal. When
`REGISTRY_REQUIRE_WRITE_API_KEY` is set, a write also needs an operator-issued bearer
key with `write` scope (`core/registry/src/core_registry/api/api_key_auth.py`). Every
write route today — listing publication, update and deletion, publisher rotation and
retirement — admits only the `seller` role
(`core/registry/src/core_registry/api/admission.py`); buyers have no registry write
until `add-buyer-compute-rfqs` adds RFQs. So a registry that vets its sellers admits a
new writer only when its operator issues a key, and a person who knows only an email
login has no key at all.

The **account service** signs a person up with an email or another sign-in method,
holds the person's **Arkhai account** — the account identity, a UUID — and vouches for
the account's key. It is outside this repository, which consumes it through the
contract this change publishes and never implements it.

This change came from the review of pull request #401 on 2026-11-27, which replaced a
delegated account authority signing every RFQ operation with buyers signing their own
(`add-buyer-compute-rfqs`, D1). Its design was settled on 2026-12-01, against release
`marketplace-v0.4.0`, the newest release tag: that release shipped the registry's
`REGISTRY_REQUIRE_WRITE_API_KEY`, its descriptor's `access.posture`, and the buyer
profile store at version 1, and signed version 2 requests, so the version 3 profile
this change extends has not shipped.

Before 1.0.0 no interface owes backward compatibility — clients and CLIs upgrade with
every release — and state owes roll-forward migration only: what a user or a service
holds migrates to what the new release expects, and nothing is deleted or started
fresh. The decisions below rely on that.

### What the account service is relied on for

The account service is relied on to keep each account's key in custody it can destroy
per key, to bind in a certificate only the key that belongs to the account it names,
to sign certificates only with the keys registries pin, and to deliver an account's
key only to that account's own login. It is not relied on for any registry decision
beyond a certificate's lifetime, nor for any write that needs no certificate. If it
stops, gated RFQ writes stop when the caller's cached certificate expires, and nothing
else does. If it lies, it can sign as any buyer whose key it holds: until buyers hold
their own keys (D2), that is the stated limit of this design.

## Decisions

### D1 — The CLI logs in to the account service with standard OAuth flows

`market login` is an OAuth 2.0 public client of the account service, configured with
its issuer (`[Account] issuer`, `client_id`, and an optional `ca_bundle_path` that only
the login client reads). It reads the issuer's authorization server metadata (RFC
8414) and signs in with the authorization code grant and PKCE over a loopback redirect
(RFC 7636, RFC 8252), or with the device authorization grant (RFC 8628) on a machine
with no browser (`--device`). How the account service signs a person in upstream —
an email code, a passkey, a social provider — is its own concern, and SCM names none.
With the one refresh token login yields, the CLI requests access tokens by resource
indicator (RFC 8707): one for the account service's own API, used for key writeback
(D2), and one for the market, which is the account certificate (D3).

The CLI never takes its issuer from a registry. A registry's descriptor names the
issuers it trusts (D6), but a CLI that logged in wherever a registry pointed would send
its user's sign-in to an issuer a hostile registry chose, and then sign with a key
that issuer wrote back and knows.

Rejected: an issuance protocol of the account service's own for login or
certificates, which the double and the hosted service would share as SCM's invention.

### D2 — The account service holds the account key until buyers hold their own

Each Arkhai account has one Ed25519 account key, so one account acts on the same
records from the CLI and from any other client of the account service. For now the
account service holds that key, and `market login` writes it back to the CLI, which
keeps it as an ordinary profile key (D9). Writeback is the one endpoint of the
contract that no standard defines; SCM's contract defines it, and the double and the
hosted service implement it.

This custody is stated plainly: until buyers hold their own keys, the account
service's operators can sign as any buyer. Signing in again recovers the key on a new
machine. A later change moves to keys each device generates and holds, enrolled to
the account by a signature of an existing key, with records owned by the account
rather than the key. Its cutover destroys the account service's copies, which leaves
the copy each CLI holds as that user's own key, and advises in the release notes that
a key the service once held may have been copied before then and is rotated for full
assurance. So that the cutover needs nothing undone, this change:

- binds the account in the certificate from the start (D3);
- stores the written-back key as an ordinary profile key, so nothing in the CLI
  depends on the service still holding it;
- writes the key back as an export, and never has the CLI ask the service to sign,
  which would make every CLI request depend on the service;
- relies on the service keeping each key in custody it can destroy per key, and
  recording which keys it has held.

Rejected:

- **The service keeps only ciphertext**, wrapped under factors only the user holds
  (a passkey's PRF output, a printed recovery code) and delivered to the CLI by a
  device link. It meets "the service cannot sign as a buyer" now, but every client of
  the service would have to sign on the user's device at once.
- **A key per device from the start.** No key ever moves, but an account used from
  two clients would hold two keys, and records owned by a key could not be managed
  from the other client until records are owned by accounts.
- **Remote signing by the service for the CLI**, which keeps the key off the
  machine but makes every CLI request depend on the service and is undone by the
  move to device keys.

### D3 — The account certificate is a key-bound JWT access token for the market

The account certificate is a JWT access token (RFC 9068) the account service issues
for the market's resource, stating that a key belongs to an Arkhai account until an
expiry:

```json
{"typ": "at+jwt", "alg": "EdDSA", "kid": "2026-12-a"}
{
  "iss": "https://accounts.example.net",
  "sub": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
  "aud": "urn:arkhai:market",
  "client_id": "arkhai-market-cli",
  "iat": 1795000000,
  "exp": 1795001800,
  "jti": "01JEXAMPLE7Q8R9S",
  "cnf": {"jkt": "0ZcOCORZNYy-DWpqq30jZyJGHTN0d2HglBV3uiguA4I"}
}
```

`sub` is the account UUID. `cnf.jkt` (RFC 7800) is the RFC 7638 thumbprint of the
account key's JWK, `{"crv":"Ed25519","kty":"OKP","x":"<the principal's
identifier>"}`, which the identity kit derives from an Ed25519 principal, whose
identifier is already the key's unpadded base64url. The account service sets it from
its own custody (D2); once devices hold their own keys, a device proves possession at
the token endpoint with DPoP (RFC 9449) and the service binds that key instead, and
nothing a registry checks changes. Refresh is the standard refresh token grant.

A verifier accepts a certificate only when its `typ` is `at+jwt`, its `alg` `EdDSA`,
its issuer pinned (D5), its signature valid under one of that issuer's pinned keys, its
`aud` the issuer's configured audience, its `exp` later than the verifier's instant
with no leeway and no further from `iat` than the verifier's bound (D8), its `sub`
present, and its `cnf.jkt` equal to the thumbprint derived from the request's signing
principal. Claims it does not read are ignored, so later claims — roles, an
organization — are additions. Verification returns the certificate's verified view:
issuer, subject, principal and expiry.

One audience serves the whole market rather than one per registry: the key binding and
the request's signed `Market-Audience` already stop anyone but the key holder reusing
a certificate at another registry, and a token per registry would only multiply
refreshes. A certificate binds only an Ed25519 principal: an EIP-191 principal is an
address, from which no key thumbprint can be derived.

The certificate states no roles. The receiver decides what an admitted account may
do (D4).

Rejected: DPoP proofs from the start, which prove nothing while the service holds the
key and need a temporary key before writeback; X.509, SSH certificates or Biscuit,
each costing more than a JWT for nothing this goal needs.

### D4 — Registry write admission adds trusted issuers under a fixed rule

The registry has no admission mode. `REGISTRY_REQUIRE_WRITE_API_KEY` keeps its
meaning, `REGISTRY_ADMISSION_ISSUERS` names the issuers it trusts, and one rule in code
decides every write:

- With the write gate off, every signed write is admitted, as today.
- With the gate on, a listing write — publication, update, deletion, publisher
  rotation and retirement — needs a write key, as today, and never accepts a
  certificate.
- With the gate on, an RFQ write needs a write key, or an account certificate from a
  trusted issuer bound to the request's signing key.

The rule is one operation the registry's write routes call, and it returns what
admitted the write — open, a write key, or a certificate with its verified view — so
`deny-banned-buyer-accounts` can refuse an account in front of it. The registry stores
nothing per account. Revoking an account at the account service takes effect when its
certificate expires.

A certificate never admits a listing write, so a registry that vets its sellers can
trust an issuer for its buyers without opening publication to everyone who signs up.
Sellers and their administrators admitted by account certificate belong to the role
and enterprise goal, through claims in the same certificate and a per-issuer scope at
the receiver, once keys are the users' own or an organization runs its own issuer.

Rejected:

- **One configured mode for every write** — open, key, or certificate. A certificate
  registry would turn away sellers holding write keys, and the deny of
  `deny-banned-buyer-accounts` and the respondents of `add-buyer-compute-rfqs` need
  keys and certificates side by side.
- **Accepted admissions configured per writer role.** Roles are each caller's own
  claim, fixed by the route, so a matrix buys nothing over the fixed rule until
  certificates carry roles.
- **One set of accepted admissions for every write**, under which a certificate
  opens listing publication on a vetted registry.
- **A list of admitted principals on the registry**, maintained by the account
  service as people sign up. It copies the service's users into every registry, grows
  with every sign-up, and the two copies drift.
- **Asking the account service on each write.** Revocation would be immediate, but
  every write would depend on that service's availability and pay a call.

### D5 — A registry pins its issuers' keys

Each `REGISTRY_ADMISSION_ISSUERS` entry names an `https` issuer, the audience its
certificates carry, its Ed25519 public keys as JWKs with their `kid`, and an optional
`max_lifetime_seconds` (D8):

```
REGISTRY_ADMISSION_ISSUERS=[{
  "issuer": "https://accounts.example.net",
  "audience": "urn:arkhai:market",
  "keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "2026-12-a", "x": "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"}]
}]
```

The keys are public configuration, in the registry's profile and the chart's values,
never in a Secret. A registry trusts a key because its own configuration names it
([`messaging.md`, "Trust comes from configured public keys"](../../../docs/guidance/engineering/messaging.md#trust-comes-from-configured-public-keys)),
and verifies every certificate offline. An issuer rotates its key by overlap: it
announces the next key, each registry operator adds it beside the current one, the
issuer signs with it, and the old key is removed once the longest certificate lifetime
has passed. A compromised key is removed by the operator's own edit.

Rejected: fetching the issuer's key set from its `jwks_uri`, which rotates with no
operator step but lets the issuer change what the registry trusts without the
registry's configuration changing, rests trust on the issuer's web host, and needs a
fetcher with its own failure handling.

### D6 — The descriptor declares write admission

The registry's signed descriptor always carries `writeAdmission`, stating whether the
write gate is on and which issuers it trusts:

```json
"access": {"posture": "public"},
"writeAdmission": {"gated": true, "issuers": ["https://accounts.example.net"]}
```

A registry that trusts no issuer declares an empty list. The registry is the authority
on its own admission, so the field is its own signed statement, and a client uses it to
know before it sends whether an RFQ write needs a certificate and whether its issuer is
trusted, rather than learning from a refusal. A field fixed by the kind of message is
always present
([`messaging.md`, "A message's kind fixes which fields it carries"](../../../docs/guidance/engineering/messaging.md#a-messages-kind-fixes-which-fields-it-carries)).

### D7 — The certificate travels in a covered field of the version 3 profile

A request admitted by certificate carries it in `Market-Admission`, as the compact JWT.
The field is covered after `market-request-origin` and before `content-digest`, so the
version 3 profile has four covered lists — with or without a resource, with or without
an admission — and the route and the registry's declared admission fix which. A
request carries the field exactly when its operation is an RFQ write, the registry
declares `gated: true`, and the caller admits by certificate rather than by write key.

Every refusal is signed through the admission core, its code among the identity kit's
wire names:

| Case | Status | Body code |
|---|---|---|
| A gated RFQ write presents neither a write key nor a certificate | 403 | `admission_required` |
| A certificate fails a check: expired, issuer not trusted, key not bound, signature, malformed, lifetime beyond the bound | 403 | `admission_refused`, naming the check |
| A listing write carries `Market-Admission` | 400 | `admission_not_accepted` |

A certificate is no secret — it is useless without the key — so a request kept as
evidence keeps it among its covered values: the request record gains `admission`
exactly when the request carried one, and the evidence verifiers rebuild the signature
base with it. The certificate names its account, so whether evidence of RFQ writes is
shown to anyone but the registry is for `add-buyer-compute-rfqs` to decide.

Rejected: `Authorization: Bearer`, uncovered and presenting a key-bound token as a
bearer one; the certificate in the body, which is not the operation's content and
would be carried differently by each route.

### D8 — Certificate lifetime, refresh and clocks

The account service issues certificates for 30 minutes, which bounds how long a
revoked account can still write. A registry checks `exp` against its own time source
with no leeway, since the party that depends on two clocks agreeing covers their
difference and the checker allows none
([`adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers the difference"](../../../docs/guidance/engineering/adversarial-design.md#where-two-clocks-must-agree-the-party-that-depends-on-it-covers-the-difference)).
It refuses a certificate whose `exp` lies more than its issuer's
`max_lifetime_seconds` — 3600 when unstated — after its `iat`, since the delay before
a revocation takes effect is a cost the registry bears and so bounds itself.

The CLI caches its certificate, owner-only, in its XDG state directory, fetches one
only when a request needs it, and refreshes it when less than twice the request skew
remains — 600 seconds at the default skew — so a request signed late in its window
still arrives before the certificate expires. When it cannot refresh — the issuer
unreachable, the refresh token expired or revoked — a command that needs a certificate
fails before sending anything, naming the issuer and the remedy, and never sends
without it; a command that needs none is unaffected
([`adversarial-design.md`, "An authority that cannot be reached has said nothing"](../../../docs/guidance/engineering/adversarial-design.md#an-authority-that-cannot-be-reached-has-said-nothing)).

### D9 — Login writes an account-bound profile and never replaces a key

`market login [--profile NAME] [--device] [--credential keyring | --credential-file PATH]`:

1. With no profile bound to this issuer and account, it creates one, named by
   `--profile` or `account`, holding the written-back key. It selects the new
   profile only when none is selected, and otherwise says how to select it.
2. With a profile already bound to the issuer and account, it checks the key's
   principal against the profile's primary and refreshes the stored session; run
   again, it changes nothing else.
3. When `--profile` names a profile holding another key, it refuses, naming both
   principals and the remedies — another profile name, or a deliberate `market
   profile rotate` — since a profile's history ties runs and payer bindings to its
   principal.
4. The environment provider, which cannot store, is refused for login.

The key and the refresh token are stored through the profile's provider, as two
references, never in metadata. The keyring and owner-only file providers gain a
`store` operation for exactly a key or a refresh token the configured account service
delivered at login. `market logout [--profile NAME]` revokes the refresh token at the
issuer (RFC 7009) and deletes it; the key stays, since it is the profile's identity
and `market profile delete` governs it.

The profile store moves to version 2, which adds to a profile one optional public
field, `account`, its issuer and subject:

```json
{"schema_version": 2, "profiles": [{"id": "3b0d6c3e-…", "name": "account",
  "primary": "ed25519:9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs",
  "credential": {"kind": "keyring.v1", "service": "arkhai-market", "entry": "3b0d6c3e-…/key"},
  "account": {"issuer": "https://accounts.example.net", "subject": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77"}}]}
```

The first command of the CLI migrates a version 1 store to version 2 once, through the
store's staged, validated, atomic commit; each version 1 profile becomes a version 2
profile with no `account`. The runtime reads only version 2, and only the migration
reads version 1. A failed migration leaves the version 1 store as it was and refuses
buyer work until it succeeds.

Commands still resolve one identity from the selected profile and its provider. An
account-bound profile only adds the certificate a request needs (D7, D8).

Rejected: importing the account key into the selected profile by rotation, which moves
fresh work to a key the service holds behind its user's back; keeping the account key
in a store of its own, which gives commands two identity sources and hides it from
run recovery and retention; keeping the account binding in a side file, which splits
one profile across two files with separate validation and atomicity.

### D10 — The operator key's header stays uncovered

The write key travels in `Authorization`, which the request signature does not cover.
Covering it would put a bearer secret among the covered values the registry keeps as
evidence of a publication, and a record with the secret stripped
([`messaging.md`, "A secret is stripped before the message is kept"](../../../docs/guidance/engineering/messaging.md#a-secret-is-stripped-before-the-message-is-kept))
no longer rebuilds the signature base. Leaving it uncovered costs nothing: stripping it
only brings a refusal, and replacing it needs another valid key. The limit is stated in
the registry's companion beside the two rules it weighs.

### D11 — Configuration

The registry reads `REGISTRY_ADMISSION_ISSUERS`, a JSON list (D5), from its profile, and
the registry chart renders it from `config.admissionIssuers`. Startup refuses, naming
the entry, a malformed entry, a duplicate issuer, an issuer whose scheme is not
`https`, a key that is not Ed25519 or repeats a `kid`, and a lifetime bound that is not
a positive integer. `REGISTRY_REQUIRE_WRITE_API_KEY` is unchanged. The buyer's TOML
gains `[Account]` (D1). The lanes' registry profiles pin the double's key, and their
buyer configuration names the double as issuer and the lane CA as its
`ca_bundle_path`.

### D12 — A double of the account service, mirroring the contract SCM publishes

`tools/account-lane-double` serves the account service's contract at
`https://account-double:8443` under the committed lane CA, beside the payments and
mediation doubles, and holds only labelled public development fixtures: its RFC 8414
metadata, the authorization code grant with PKCE and the device authorization grant,
the token endpoint with refresh and resource indicators, key writeback, revocation, and
certificates signed with a committed development key. Its controls, added to
`tools/lane-double-controls` and each a deterministic step, program the account that
signs in, approve a pending device code, and expire or revoke a refresh token; its
clock is lane time, so the certificates it issues agree with the lane's registry. The
browser step of the code flow is answered for the programmed account, with no browser.

No producer exists to mirror, so the double mirrors the contract SCM publishes:
`marketplace-identity`'s requirements and the test vectors beside them, which the
hosted account service conforms to. Its README states that deviation from
[`test-doubles.md`, "A double mirrors its producer"](../../../docs/guidance/engineering/test-doubles.md#a-double-mirrors-its-producer).

### D13 — No custom security mechanism

Every flow and format is a published standard implemented with an existing library: an
OAuth client (Authlib) for PKCE, refresh and resource indicators, with the device grant's
few standard requests beside it, and a JOSE library (`joserfc`) for EdDSA, JWK
thumbprints and JWT validation. The writeback endpoint is the one surface SCM defines.

### D14 — This change proves the admission rule; the RFQ change proves its use

No production route admits a certificate until `add-buyer-compute-rfqs` adds RFQ
writes. This change proves certificate verification at unit level with vectors — an
expired certificate, a foreign issuer, an unbound key, a bad signature, a malformed
token, a lifetime beyond the bound — and proves the registry's admission rule at
integration level on the composed registry, through a route its tests mount, with the
real listing routes refusing a certificate. It proves `market login`, writeback into a
keyring and a secret file, refresh, logout and an unreachable issuer against the double
at integration level, and its lane proves the login end to end: a buyer logs in through
the double, the written-back key lands in its profile, and a signed read at the lane's
registry succeeds under it. `add-buyer-compute-rfqs` calls the rule on its write
routes, proves RFQ writes admitted and refused on them, and owns Goal 9's posting lane.

Rejected: merging this change into `add-buyer-compute-rfqs`, which joins two
acceptance boundaries into one change; a production route used only by a lane; leaving
the admission rule to the RFQ change, which would make `deny-banned-buyer-accounts`
wait on RFQs for the rule it guards.

### D15 — Terms

The **account service**, the **Arkhai account** and the **account certificate** are
the market's terms for the service that signs people up, the identity it holds, and the
certificate binding a key to that identity. "Buyer account service" is not used: the
account is a person's, whatever role they take.

### Implementation cadence

Two rounds, each of two sessions, each round reviewed before the next:

- **Round 1, the contracts and the server side.** Session 1, the identity kit: the
  key thumbprint, certificate verification and its view, `Market-Admission` in the
  version 3 profile and the evidence record, and the providers' `store` operation.
  Session 2, the registry: `REGISTRY_ADMISSION_ISSUERS` and its startup refusals, the
  admission rule and its refusals, listing routes refusing a certificate, the
  descriptor's `writeAdmission`, and the typed client's certificate source and field.
- **Round 2, the double and the CLI.** Session 1, the double, its controls and the
  contract's test vectors. Session 2, the CLI: the profile store's version 2 and its
  migration, `market login` and `market logout`, the certificate cache and refresh,
  and the lane scenario.

Round 1 fixes the formats every round 2 piece consumes, so its review catches a format
error before anything is built on it.

## Open Questions

### Q1 — Qualification against the hosted account service

Repository tests and lanes run against the double. Qualifying the CLI login and an
admitted RFQ write against the hosted account service is blocked on that service
existing; it is revisited once the hosted service reaches a test environment, when
the lanes run against it as the payments helper runs against an external target.

## Verification

Unit tests prove certificate verification against vectors, the key thumbprint, the
version 3 profile's four covered lists with `Market-Admission`, and evidence records
keeping an admission. Integration tests prove the registry's admission rule on the
composed registry — open, a write key, a trusted certificate, and each refusal — the
listing routes refusing a certificate, the issuer configuration's startup refusals, the
descriptor's `writeAdmission`, and, against the double, `market login` by both grants,
writeback into a keyring and a secret file, an existing profile's refusal, refresh,
logout, an unreachable issuer, and the profile store's migration. A lane logs a buyer in
through the double and makes a signed read at the lane's registry under the
written-back key.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1–D3, D7–D9, D13 | `openspec/specs/marketplace-identity/spec.md`, `architecture.md` and `configuration.md`; `docs/buyer-quickstart.md` |
| D4–D6, D10, D11 | `openspec/specs/registry-discovery/spec.md`, `architecture.md` and `configuration.md`; `docs/development/DEPLOYMENT_AND_CONFIG.md`; `docs/operator-handbook.md` |
| D12, D14 | `docs/development/TESTING.md`; `docs/guidance/repository/lane-doubles.md` |
| D15 | `docs/development/ARCHITECTURE.md`, "Shared vocabulary and identities" |
| Compatibility before 1.0.0 | `docs/guidance/repository/package-versions.md` |
| Goal 9's custody gap; sellers by account certificate | `docs/development/ROADMAP.md` |
