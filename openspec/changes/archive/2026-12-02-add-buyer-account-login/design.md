# Design: add-buyer-account-login

## Context

The buyer CLI signs with the selected buyer profile's key, resolved through an OS
keyring, a strict owner-readable file, or an environment reference
([marketplace identity](../../../../docs/development/ARCHITECTURE.md#marketplace-identity)).
A profile is created by generating or importing a key
(`core/buyer/src/core_buyer/profile_service.py`), and its credential providers can
generate, load and delete a key but not store one handed to them
(`kit/identity/src/market_identity/credentials.py`).

Every authority authenticates its requests through the admission core,
`AdmissionCore` in `kit/authenticated-requests`
(`kit/authenticated-requests/src/market_authenticated_requests/core.py`): it verifies
the version 3 signature, checks the operation, audience, freshness, role and trust,
reserves the request for replay, and signs every answer. Four authorities build one:
the registry, the storefront core, compute provisioning and the API-credits service.
`kit/identity` holds the version 3 profile, its wire names and the evidence records.

Every registry write is signed by its caller's principal. When
`REGISTRY_REQUIRE_WRITE_API_KEY` is set, a write also needs an operator-issued bearer
key with `write` scope, checked inside the handler by `require_write_access`
(`core/registry/src/core_registry/api/api_key_auth.py`) on the five write routes:
listing publication, update and deletion, publisher rotation and retirement. Each
admits only the `seller` role (`core/registry/src/core_registry/api/admission.py`);
buyers have no registry write until `add-buyer-compute-rfqs` adds RFQs. So a registry
that vets its writers admits a new one only when its operator issues a key, and a
person who knows only an email login has no key at all. An identity is a bare key:
nothing can state that a key belongs to an account, although the identity
specification anticipates an account as a subject apart from the principal ("A buyer
MAY use its principal directly as its subject when no separate account exists").

The **account service** signs a person up with an email or another sign-in method,
holds the person's **Arkhai account** — the account identity, a UUID — and vouches for
the account's key. It is outside this repository, which consumes it through the
contract this change publishes and never implements it. The owner's team builds the
hosted account service, and this design is the source of that service's own change, so
the contract is written as the account service's obligations.

This change came from the review of pull request #401 on 2026-11-27, which replaced a
delegated account authority signing every RFQ operation with buyers signing their own
(`add-buyer-compute-rfqs`, D1). Its design was first settled on 2026-12-01 and returned
to design the same day by the triage of its design review, which separated
authenticating who signed, an account included, from what each route allows. It is
settled against release `marketplace-v0.4.0`, the newest release tag: that release
shipped the registry's `REGISTRY_REQUIRE_WRITE_API_KEY`, its descriptor's
`access.posture`, the buyer profile store at version 1, and signed version 2
requests, so the version 3 profile this change extends has not shipped.

Before 1.0.0 no interface owes backward compatibility — clients and CLIs upgrade with
every release — and state owes roll-forward migration only: what a user or a service
holds migrates to what the new release expects, and nothing is deleted or started
fresh. The decisions below rely on that.

### What the account service is relied on for

The account service is relied on to keep each account's one key in custody it can
destroy per key, recording which keys it has held; to bind in a certificate only the
key that belongs to the account it names; to sign certificates only with the keys
registries pin; to deliver an account's key only to that account's own login; and to
serve its metadata and every endpoint over `https`. It is not relied on for any
authority's decision beyond a certificate's lifetime, nor for any request that is
granted without an account. If it stops, grants to accounts stop when the caller's
cached certificate expires, and nothing else does: the CLI then signs without a
certificate (D8). If it lies, it can sign as any buyer whose key it holds: until buyers
hold their own keys (D2), that is the stated limit of this design.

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
indicator (RFC 8707): one for the writeback endpoint, whose URL is its resource (D2),
and one for the market, `urn:arkhai:market`, which is the account certificate (D3).

Every exchange is over verified TLS. The configured issuer must be an `https` URL; the
metadata's `issuer` must equal it exactly (RFC 8414 §3.3); and every endpoint the
metadata names — authorization, token, device authorization, revocation and writeback —
must be `https`, verified against the system roots or `ca_bundle_path`. Login refuses
before sending anything when any of these fails, naming the setting or endpoint. No
setting admits plain HTTP: login receives a refresh token and a private key, and an
opt-in in the buyer's configuration is one a real configuration would copy. The RFC
8252 loopback redirect, `http://127.0.0.1:<port>`, is the CLI's own listener and is
exempt. Tests reach the double over `https` under the lane CA, and in-process tests
through a test transport.

The CLI never takes its issuer from a registry. A registry's descriptor names the
issuers it trusts (D6), but a CLI that logged in wherever a registry pointed would send
its user's sign-in to an issuer a hostile registry chose, and then sign with a key
that issuer wrote back and knows.

Rejected: an issuance protocol of the account service's own for login or
certificates, which the double and the hosted service would share as SCM's invention;
a plain-HTTP opt-in for local use, as the registry bootstrap client has, which guards a
public descriptor where this path delivers a private key, and which no test needs.

### D2 — The account service holds the account key until buyers hold their own

Each Arkhai account has exactly one current Ed25519 account key, so one account acts on
the same records from the CLI and from any other client of the account service. For
now the account service holds that key, and `market login` writes it back to the CLI,
which keeps it as an ordinary profile key (D9).

**Writeback** is the one exchange of the contract that no standard defines. The
account service MUST:

- name the endpoint in its metadata as `arkhai_key_writeback_endpoint`, an extension
  parameter RFC 8414 §2 admits, at an `https` URL (D1); that URL is the resource
  indicator of the access token that authorizes it;
- answer `GET` with `Authorization: Bearer <access token for that resource>` (RFC
  6750), no body and no query, refusing a request carrying a query with `400`;
- answer `200` with `Content-Type: application/json` and `Cache-Control: no-store`,
  whose body is exactly

  ```json
  {"format": "arkhai.account-key-writeback.v1",
   "sub": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
   "key": {"kty": "OKP", "crv": "Ed25519",
           "x": "9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs",
           "d": "<the private key, unpadded base64url>"}}
  ```

  `sub` being the account the token names, and `key` the account's private JWK (RFC
  8037);
- answer an unusable token with RFC 6750's `401 invalid_token` or `403
  insufficient_scope`;
- return the account's one current key, the key every certificate it issues for the
  account binds, and not rotate it before the device-key cutover;
- issue certificates of 30 minutes (D8), and sign them only with keys registries pin.

The CLI refuses a writeback answer, storing nothing, when a field is missing or extra,
the `format` is another, the key is not Ed25519, or `x` is not the public key of `d`;
an error status it reports naming the issuer and the status. Before writing any
profile state, login reconciles the key with the market certificate it obtained over
D1's verified channel from its own configured issuer, reading its claims: the
writeback `sub` must equal the certificate's `sub`, the key's thumbprint the
certificate's `cnf.jkt`, and, on a repeat login, the key's principal the bound
profile's primary (D9). A mismatch refuses login, naming the two values that disagree,
and stores nothing. The request carries no query and the answer one key because the
token already names the account, and `cnf.jkt` binds exactly one key: a selector or a
list would give the service a second way to name the account, or ship private keys the
CLI discards. The `format` tag versions the body; the device-key cutover retires the
endpoint rather than extending it.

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
- **An existing standard endpoint for the key.** None delivers an account's private
  key; bending one, such as an OpenID Connect userinfo response, would be more custom
  than this exchange.
- **A fixed path under the issuer**, simpler than a metadata parameter but taking the
  endpoint's placement from the service.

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
nothing an authority checks changes. Refresh is the standard refresh token grant.

A verifier accepts a certificate only when its `typ` is `at+jwt`, its `alg` `EdDSA`,
its issuer one it trusts (D5), its signature valid under one of that issuer's pinned
keys, its `aud` the issuer's configured audience, its `exp` such that `now < exp <= now
+ max_lifetime_seconds` on the verifier's own time source with no leeway (D8), its
`iat` and `sub` present, and its `cnf.jkt` equal to the thumbprint derived from the
request's signing principal. `iat` is required, as RFC 9068 requires it, but not
compared: a bound on `exp` from the verifier's instant needs no tolerance, where a
check of `iat` against it would refuse every fresh certificate from an issuer whose
clock runs ahead. Claims it does not read are ignored, so later claims — roles, an
organization — are additions. Verification returns the certificate's verified view:
issuer, subject, principal and expiry.

One audience serves the whole market rather than one per registry: the key binding and
the request's signed `Market-Audience` already stop anyone but the key holder reusing
a certificate at another authority, and a token per authority would only multiply
refreshes. A certificate binds only an Ed25519 principal: an EIP-191 principal is an
address, from which no key thumbprint can be derived.

The certificate states no roles. It is a fact about the signer; what an authenticated
account may do is each route's policy (D4).

Rejected: DPoP proofs from the start, which prove nothing while the service holds the
key and need a temporary key before writeback; X.509, SSH certificates or Biscuit,
each costing more than a JWT for nothing this goal needs; bounding `exp - iat` against
the verifier's bound, which a certificate with a future `iat` passes for as long as
its issuer likes, defeating the revocation bound D8 claims.

### D4 — Each write route's policy grants to write keys and authenticated accounts

Who signed is authentication; what a signer may do is authorization, and the two are
separate. The account is authenticated before any route runs (D7); a route's policy
decides what it grants to. The registry has no admission mode:
`REGISTRY_REQUIRE_WRITE_API_KEY` keeps its meaning, and one rule in code, `admit_write`,
decides every write. Each route declares whether it grants to accounts: the five
listing and publisher write routes do not; the RFQ write routes of
`add-buyer-compute-rfqs` will. "Key" is `Authorization: Bearer`:

| Gate | Route grants to accounts | Key | Account | Outcome |
|---|---|---|---|---|
| off | either | any, ignored as today | any | admitted, `open` |
| on | either | write-scoped, valid | any | admitted, `write_key` |
| on | either | invalid or revoked | any | signed 401, `"Invalid or revoked API key"`, as today |
| on | either | read-scoped | any | signed 403, `"Write access requires a write-scoped API key"`, as today |
| on | no | none | any | signed 403 `admission_required`, `"accepts": ["write_key"]` |
| on | yes | none | authenticated | admitted, `account` |
| on | yes | none | none | signed 403 `admission_required`, `"accepts": ["write_key", "account"]` |

A key that is sent is judged alone: a failing key is refused even where an account
would have granted the write, so each request has one outcome and a revoked key is
surfaced to its holder. With both a valid key and an account, the key grants. The
refusal of a gated write presenting no grant names in `accepts` what the route grants
on, which the descriptor already discloses, so the CLI can name the remedy — an
operator key or `market login`. The rule returns what granted the write and the
authenticated account, whatever granted it:

```python
admission = admit_write(admitted, request, db, accounts=True)
# WriteAdmission(granted_by="account",            # "open" | "write_key" | "account"
#                account=AccountView(issuer="https://accounts.example.net",
#                                    subject="7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
#                                    principal=..., expires_at=1795001800))  # None when none
```

so `deny-banned-buyer-accounts` can refuse an account in front of it, a key-admitted
write that carries one included. The registry stores nothing per account. Revoking an
account at the account service takes effect when its certificate expires.

A listing route never grants to an account, so a registry that vets its sellers can
trust an issuer for its buyers without opening publication to everyone who signs up.
Sellers and their administrators authenticated by account — at a registry, a
storefront or a site — belong to the role and enterprise goal, through claims in the
same certificate and a per-issuer scope at the receiver, once keys are the users' own
or an organization runs its own issuer; that needs configuration and a policy, no new
mechanism. A seller's publication evidence, which buyers verify, would then carry its
certificate and so its account subject.

Rejected:

- **One configured mode for every write** — open, key, or certificate. A certificate
  registry would turn away sellers holding write keys, and the deny of
  `deny-banned-buyer-accounts` and the respondents of `add-buyer-compute-rfqs` need
  keys and accounts side by side.
- **Accepted admissions configured per writer role.** Roles are each caller's own
  claim, fixed by the route, so a matrix buys nothing over the fixed rule until
  certificates carry roles.
- **The certificate as a write credential of RFQ routes**, refused on listing routes,
  which ties who the signer is to what it asks and makes the field's presence depend
  on the route and the gate.
- **A failing key falling back to the account**, which doubles the cases, makes two
  refusals conditional on another credential, and hides an operator's revocation from
  the person it was aimed at.
- **A key and an account together refused**, which refuses every write of an
  account-bound buyer that also holds an operator key, since the CLI attaches its
  certificate to every request (D8).
- **A list of admitted principals on the registry**, maintained by the account
  service as people sign up. It copies the service's users into every registry, grows
  with every sign-up, and the two copies drift.
- **Asking the account service on each write.** Revocation would be immediate, but
  every write would depend on that service's availability and pay a call.

### D5 — An authority pins its issuers' keys

Each `REGISTRY_ACCOUNT_ISSUERS` entry names an `https` issuer, the audience its
certificates carry, its Ed25519 public keys as JWKs with their `kid`, and an optional
`max_lifetime_seconds` of at least 2100 (D8):

```
REGISTRY_ACCOUNT_ISSUERS=[{
  "issuer": "https://accounts.example.net",
  "audience": "urn:arkhai:market",
  "keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "2026-12-a", "x": "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"}]
}]
```

The keys are public configuration, in the registry's profile and the chart's values,
never in a Secret. An authority trusts a key because its own configuration names it
([`messaging.md`, "Trust comes from configured public keys"](../../../../docs/guidance/engineering/messaging.md#trust-comes-from-configured-public-keys)),
and verifies every certificate offline. An issuer rotates its key by overlap: it
announces the next key, each operator adds it beside the current one, the issuer signs
with it, and the old key is removed once the longest certificate lifetime has passed.
A compromised key is removed by the operator's own edit.

Rejected: fetching the issuer's key set from its `jwks_uri`, which rotates with no
operator step but lets the issuer change what the authority trusts without the
authority's configuration changing, rests trust on the issuer's web host, and needs a
fetcher with its own failure handling.

### D6 — The descriptor declares its account issuers and its write gate

The registry's signed descriptor always carries both, apart:

```json
"access": {"posture": "public"},
"accountIssuers": ["https://accounts.example.net"],
"writeAdmission": {"gated": true}
```

`accountIssuers` lists the issuers the registry authenticates accounts from,
`REGISTRY_ACCOUNT_ISSUERS`' issuers, an empty list when it trusts none; `gated` states
`REGISTRY_REQUIRE_WRITE_API_KEY`. The registry is the authority on both, so each is its
own signed statement: a client uses `accountIssuers` to decide whether to attach its
certificate (D8), and `gated` to know whether a write needs a grant, rather than
learning from a refusal. A field fixed by the kind of message is always present
([`messaging.md`, "A message's kind fixes which fields it carries"](../../../../docs/guidance/engineering/messaging.md#a-messages-kind-fixes-which-fields-it-carries)).
The strict descriptor model gains both fields, so a 0.4.0 reader refuses the new
descriptor, which before 1.0.0 is owed nothing.

Rejected: the issuers under `writeAdmission`, which joins who an authority
authenticates to what it grants; issuer entries as objects
(`[{"issuer": "…"}]`), which a later change can adopt at no compatibility cost before
1.0.0, while the client needs only the URL.

### D7 — The certificate travels in `Market-Account` and authenticates the signer's account at any authority

A signer authenticating an account carries its certificate, the compact JWT, in
`Market-Account`, on any request to any authority. The version 3 request signature
covers it after `market-request-origin` and before `content-digest`, so a request
addressed by `Market-Audience` has four covered lists — with or without
`market-resource`, and with or without `market-account`. A signed delivery covering
`@target-uri` is sent by an authority, never carries the field, and keeps its two
lists; responses do not change. A public operation's request carrying it is malformed,
as one carrying any signed-only field is.

Whether a signer authenticates an account is part of the request's kind, as its
principal's scheme is, and the covered list declares it before any field is read. So
presence follows the kind, never the route, the authority's configuration, or another
field's value, which is how the field meets "A message's kind fixes which fields it
carries". Leaving the field out skips no check protecting the receiver: a grant to an
account is then not made, which costs only the sender
([`adversarial-design.md`, "A party lies to gain, never to lose"](../../../../docs/guidance/engineering/adversarial-design.md#a-party-lies-to-gain-never-to-lose)).

The admission core verifies it, on every authority alike. `AdmissionCore` takes the
authority's `account_issuers`, empty by default; after the trust check and before the
replay reservation it verifies a present certificate (D3) at its own clock, and either
refuses the request or adds the verified account to the admitted request
(`Admitted.account`). An authority trusting no issuer refuses every certificate: a
receiver that checks a message whole cannot ignore a credential it was handed
([`adversarial-design.md`, "A message has one meaning, and is recognised whole before it is acted on"](../../../../docs/guidance/engineering/adversarial-design.md#a-message-has-one-meaning-and-is-recognised-whole-before-it-is-acted-on)).
The registry passes `REGISTRY_ACCOUNT_ISSUERS`; the storefront core, compute
provisioning and the API-credits service pass none. The pieces sit by layer: the
thumbprint, `AccountIssuer`, `AccountView` and `verify_account_certificate(token, *,
principal, issuers, now)` in `kit/identity`, pure, which the CLI's login also uses and
which adds `joserfc` to the kit's allowlist; the issuer trust and the refusal in the
admission core; `sign_market_request(account=…)` in the identity kit for every client.

A refusal is a signed 401, as the core's other authentication refusals are, whose body
names the failed check, in this order:

```json
{"code": "account_certificate_refused", "check": "expired"}
```

| `check` | When |
|---|---|
| `malformed` | Not a compact JWS, another `typ` or `alg`, or a required claim missing |
| `principal_scheme` | The signer's principal is not Ed25519 |
| `issuer_not_trusted` | The issuer is not among the authority's, which an authority trusting none answers to every certificate |
| `signature` | No pinned key of the issuer verifies it, an unknown `kid` included |
| `audience` | `aud` is not the issuer's configured audience |
| `expired` | `exp` is at or before the authority's instant |
| `lifetime` | `exp` is later than the authority's instant plus `max_lifetime_seconds` |
| `not_bound` | `cnf.jkt` is not the thumbprint of the signing principal |

The code is among the identity kit's refusal codes. Naming the check discloses the
authority's expectation, never a secret.

A certificate is no secret — it is useless without the key — so a request kept as
evidence keeps it among its covered values: the request record gains `account` exactly
when the request carried one, and the evidence verifiers rebuild the signature base
with it. The certificate names its account, so whether evidence of RFQ writes is shown
to anyone but the registry is for `add-buyer-compute-rfqs` to decide.

Rejected: `Authorization: Bearer`, uncovered and presenting a key-bound token as a
bearer one; the certificate in the body, which is not the operation's content and
would be carried differently by each route; a field present by route and gate, which
makes one operation's spelling depend on the authority's configuration; the field
always present with a placeholder, which the fixed-fields rule forbids; verification
by each route, which makes authenticating who signed route-specific; a 403 refusal,
which now means authorization (D4).

### D8 — Certificate lifetime, refresh and clocks

The account service issues certificates for 30 minutes, which bounds how long a
revoked account can still be granted anything. An authority checks `exp` against its
own time source with no leeway, since the party that depends on two clocks agreeing
covers their difference and the checker allows none
([`adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers the difference"](../../../../docs/guidance/engineering/adversarial-design.md#where-two-clocks-must-agree-the-party-that-depends-on-it-covers-the-difference)).
It refuses a certificate whose `exp` lies more than its issuer's
`max_lifetime_seconds` — 3600 when unstated — after its own instant, since the delay
before a revocation takes effect is a cost the authority bears and so bounds itself.
The bound is at least 2100, which startup enforces (D11): the 30-minute issuance plus
300 seconds, the market's default request skew, for an issuer whose clock runs ahead of
the authority's. A bound below that would refuse every fresh certificate, and below the
CLI's 600-second refresh margin every certificate the CLI sends, while the descriptor
still lists the issuer as trusted (review 30's F1). The bound cannot bring a revocation
in sooner than issuance does — a revoked account's last certificate lasts its 30
minutes whatever the authority allows — so it serves as a ceiling against an issuer, or
a stolen issuer key, minting longer certificates. A cap tighter than 30 minutes is
shorter issuance, designed together with the CLI's refresh margin when one is needed.

The CLI reads each registry's descriptor once per command, before its first signed
request there, and caches nothing across commands, since a copy of the authority's
statement decides nothing
([`adversarial-design.md`, "A copy of another party's rule only avoids a refusal"](../../../../docs/guidance/engineering/adversarial-design.md#a-copy-of-another-partys-rule-only-avoids-a-refusal)).
When the selected profile is account-bound and the descriptor's `accountIssuers` lists
its issuer, the CLI attaches its certificate to every request to that registry; no
other authority publishes a descriptor, so none receives one. It caches its
certificate, owner-only, in its XDG state directory, and refreshes it when less than
twice the request skew remains — 600 seconds at the default skew — so a first attempt
signed late in its window still arrives before the certificate expires.

Attachment is best effort. When the CLI cannot obtain a fresh certificate — the issuer
unreachable, the refresh token expired or revoked, or no session after logout — it
sends the request without the field and warns, naming the issuer and the remedy
(`market login`). The request then authenticates as its principal alone, and the
route's policy decides: a read proceeds, and a gated write that needs a grant is
refused with `admission_required`, which the CLI reports with the issuer and the
remedy. The registry client takes a certificate source that answers either a
certificate or the reason it has none, so the CLI explains the refusal from the source
without reading the client's internals. The account service's silence is read as
neither a grant nor a refusal of anything; the CLI only proves less of who it is
([`adversarial-design.md`, "An authority that cannot be reached has said nothing"](../../../../docs/guidance/engineering/adversarial-design.md#an-authority-that-cannot-be-reached-has-said-nothing)),
and work that needs no account does not wait on that service
([`adversarial-design.md`, "Work a party can do alone does not wait for others"](../../../../docs/guidance/engineering/adversarial-design.md#work-a-party-can-do-alone-does-not-wait-for-others)).
A refused write's outcome is recorded under its request ID, so the CLI sends a new
request, under a new request ID, once the buyer has logged in again.

Leaving the certificate out costs only the sender, with one exception for a later
change: a banned account could present as its bare principal. Each account has exactly
one key (D2), so `deny-banned-buyer-accounts` can deny that principal too.

Rejected: failing every request to a trusting registry when no certificate can be
had, which stops a buyer's reads there with the account service; failing before
sending only the operations the client marks as granted to accounts, which puts a copy
of each authority's route policy in the client, wrong wherever a registry's gate is
off; attaching only on operations that use an account, which makes authenticating who
signed route-specific.

### D9 — Login writes an account-bound profile and never replaces a key

`market login [--profile NAME] [--device] [--credential keyring | --credential-file PATH]`:

1. With no profile bound to this issuer and account, it creates one, named by
   `--profile` or `account`, holding the written-back key. It selects the new
   profile only when none is selected, and otherwise says how to select it.
2. With a profile already bound to the issuer and account, it checks the key's
   principal against the profile's primary and stores the new refresh token at the
   same session reference; run again, it changes nothing else. A key that differs from
   the primary is refused, naming both principals, and nothing is stored.
3. When `--profile` names a profile holding another key, it refuses, naming both
   principals and the remedy — another profile name — since a profile's history ties
   runs and payer bindings to its principal.
4. The environment provider, which cannot store, is refused for login.

The key and the refresh token are stored through the profile's provider, as two
references, never in metadata. The keyring and owner-only file providers gain a
`store` operation for exactly a key or a refresh token the configured account service
delivered at login. `market logout [--profile NAME] [--local]` first revokes the
refresh token at the issuer (RFC 7009); once the issuer answers `200`, it deletes the
token and the cached certificate (D8) and sets the session reference to `null`. The
account binding and the key stay, since the key is the profile's identity and `market
profile delete` governs it. When revocation fails — the issuer unreachable, or any
other status — logout changes nothing locally and exits non-zero, naming the issuer and
the failure, with two remedies: run it again, or `market logout --local`. Revoking is
safe to repeat, since RFC 7009 answers `200` for a token already invalid. `--local`
makes the same local deletion without revoking and warns that the issuer has not
confirmed revocation, so the refresh token stays usable there until it expires; a buyer
whose issuer is down can still end the session on this machine without deleting the
profile (review 30's F2). `market profile delete` deletes the session secret beside the key.
`market profile rotate` refuses an account-bound profile: rotating would move it to a
key no certificate binds, and the account service does not rotate an account's key
before the device-key cutover (D2). A command whose request would carry a certificate,
on a profile whose session is `null`, signs without one (D8) and names `market login`
as the remedy.

The profile store moves to version 2, which adds to a profile one optional field,
`account`: its issuer, subject and session reference:

```json
{"schema_version": 2, "revision": 4,
 "selected_profile_id": "3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d",
 "profiles": [{
   "profile_id": "3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d",
   "name": "account", "state": "active",
   "primary_principal": {"scheme": "ed25519", "identifier": "9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs"},
   "principal_history": [{
     "principal": {"scheme": "ed25519", "identifier": "9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs"},
     "credential_reference": {"provider": "keyring.v1", "locator": "arkhai-market/3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d/key"},
     "state": "primary", "added_at": "2026-12-01T10:00:00Z"}],
   "authority_payer_bindings": [],
   "account": {
     "issuer": "https://accounts.example.net",
     "subject": "7f3c2b9e-4d1a-4c8e-9a52-3e8b6d0f1a77",
     "session": {"provider": "keyring.v1", "locator": "arkhai-market/3b0d6c3e-5f1a-4b7e-9c2d-8a6f0e1b2c3d/session"}},
   "created_at": "2026-12-01T10:00:00Z", "updated_at": "2026-12-01T10:00:00Z"}]}
```

`account` is absent on a profile login never wrote, every profile migrated from version
1 among them. When present it always carries `issuer`, `subject` and `session`;
`session` is a credential reference of the key's shape, through the same provider, or
`null` when no session is live. The first command of the CLI migrates a version 1
store to version 2 once, through the store's staged, validated, atomic commit; each
version 1 profile becomes a version 2 profile with no `account`. The runtime reads only
version 2, and only the migration reads version 1. A failed migration leaves the
version 1 store as it was and refuses buyer work until it succeeds.

Commands still resolve one identity from the selected profile and its provider. An
account-bound profile only adds the certificate its requests carry (D7, D8).

Rejected: importing the account key into the selected profile by rotation, which moves
fresh work to a key the service holds behind its user's back; keeping the account key
in a store of its own, which gives commands two identity sources and hides it from
run recovery and retention; keeping the account binding in a side file, which splits
one profile across two files with separate validation and atomicity; a separate
per-profile session object, which pays only if one profile could log in to several
account services, and a profile binds one.

### D10 — The operator key's header stays uncovered

The write key travels in `Authorization`, which the request signature does not cover.
Covering it would put a bearer secret among the covered values the registry keeps as
evidence of a publication, and a record with the secret stripped
([`messaging.md`, "A secret is stripped before the message is kept"](../../../../docs/guidance/engineering/messaging.md#a-secret-is-stripped-before-the-message-is-kept))
no longer rebuilds the signature base. Leaving it uncovered costs nothing: stripping
it only brings a refusal or, where the request carries an account, a grant to that
account; replacing it needs another valid key; and adding an invalid one brings the
refusal D4's strict rule gives, no more than dropping the request, which anyone on the
path can do. The limit is stated in the registry's companion beside the two rules it
weighs.

### D11 — Configuration

The registry reads `REGISTRY_ACCOUNT_ISSUERS`, a JSON list (D5), from its profile, and
the registry chart renders it from `config.accountIssuers`. Startup refuses, naming
the entry, a malformed entry, a duplicate issuer, an issuer whose scheme is not
`https`, a key that is not Ed25519 or repeats a `kid` within its entry, and a lifetime
bound that is not an integer of at least 2100 (D8). `REGISTRY_REQUIRE_WRITE_API_KEY` is unchanged.
No other authority gains a setting: each passes no issuers to its admission core. The
buyer's TOML gains `[Account]` (D1). The lanes' registry profiles pin the double's key,
and their buyer configuration names the double as issuer and the lane CA as its
`ca_bundle_path`.

### D12 — A double of the account service, mirroring the contract SCM publishes

`tools/account-lane-double` serves the account service's contract at
`https://account-double:8443` under the committed lane CA, beside the payments and
mediation doubles, and holds only labelled public development fixtures: its RFC 8414
metadata with `arkhai_key_writeback_endpoint`, the authorization code grant with PKCE
and the device authorization grant, the token endpoint with refresh and resource
indicators, key writeback (D2), revocation, and certificates signed with a committed
development key. It derives `cnf.jkt` with `joserfc` itself rather than through the
identity kit, so the vectors are met by two implementations. Its controls, added to
`tools/lane-double-controls` and each a deterministic step, program the account that
signs in, approve a pending device code, and expire or revoke a refresh token; its
clock is lane time, so the certificates it issues agree with the lane's registry. The
browser step of the code flow is answered for the programmed account, with no browser.

No producer exists to mirror, so the double mirrors the contract SCM publishes:
`marketplace-identity`'s requirements, written as the account service's obligations,
and the test vectors beside them, which the hosted account service conforms to. Its
README states that deviation from
[`test-doubles.md`, "A double mirrors its producer"](../../../../docs/guidance/engineering/test-doubles.md#a-double-mirrors-its-producer).

### D13 — Standards wherever one exists, and the few surfaces SCM defines

The flows and formats are published standards wherever one exists: the OAuth grants
and metadata (RFC 6749, 7636, 8252, 8628, 8707, 7009, 8414) and bearer use (RFC 6750);
the JWT access token (RFC 9068), its `cnf` claim (RFC 7800), and JWKs with their
thumbprints (RFC 7517, 8037, 7638); and HTTP Message Signatures (RFC 9421). Three
surfaces are this design's own: the writeback exchange (D2), `Market-Account` and its
covered position (D7), and the refusal codes `account_certificate_refused` and
`admission_required` (D4, D7). Every standard part is implemented with an existing
library — an OAuth client (Authlib) for PKCE, refresh and resource indicators, with the
device grant's few standard requests beside it, and a JOSE library (`joserfc`) for
EdDSA, JWK thumbprints and JWT validation — and nothing is a cryptographic construction
of SCM's own.

### D14 — This change proves account authentication and the write rule; the RFQ change proves their use

No production route grants to an account until `add-buyer-compute-rfqs` adds RFQ
writes. This change proves certificate verification at unit level with vectors — each
refusal check, an `exp` beyond the authority's bound, a fresh certificate from an issuer
300 seconds ahead accepted at the minimum bound, a future `iat` with a 30-minute `exp`
after it, and an EIP-191 signer — and the profile's four covered lists. It proves
at integration level, on composed authorities: the registry's admission core admitting
a trusted, bound certificate and refusing each failure with its check; a storefront,
which trusts no issuer, refusing a certificate with `issuer_not_trusted`; `admit_write`
over every row of D4's table, through a route its tests mount that grants to accounts,
with the real listing routes not counting an account; and an exact retry re-signed with
a refreshed certificate answered from its recorded outcome. It proves `market login`,
writeback into a keyring and a secret file, the reconciliation refusals, refresh,
logout with its failed revocation and `--local`, an unreachable issuer and best-effort
attachment against the double at
integration level, and its lane proves the login end to end: a buyer logs in through
the double, the written-back key lands in its profile, and a signed read carrying the
certificate succeeds at the lane's registry, which pins the double's issuer.
`add-buyer-compute-rfqs` declares its write routes as granting to accounts, proves RFQ
writes admitted and refused on them, and owns Goal 9's posting lane.

The registry's typed client signs only the routes it knows, so it cannot reach the
mounted route: the rows of D4's table for a route granting to accounts are proven on the server side, by
requests signed through the identity kit and sent as raw HTTP, every answer verified as
the client verifies one, while the typed client carries a certificate on the real write
routes. Those raw calls are debt under
[`integration-tests.md`, "No raw calls: the typed client is the contract"](../../../../docs/guidance/engineering/integration-tests.md#no-raw-calls-the-typed-client-is-the-contract),
owned by `add-buyer-compute-rfqs`, whose RFQ write routes are the first a typed client
method reaches that grant to accounts; its design records the obligation. For the same
reason the CLI's explanation of an `admission_required` refusal naming `account` is
proven here at unit level only (review 40's F1).

Rejected: merging this change into `add-buyer-compute-rfqs`, which joins two
acceptance boundaries into one change; a production route used only by a lane; leaving
the write rule to the RFQ change, which would make `deny-banned-buyer-accounts` wait on
RFQs for the rule it guards.

### D15 — Terms

The **account service**, the **Arkhai account** and the **account certificate** are
the market's terms for the service that signs people up, the identity it holds, and the
certificate binding a key to that identity. "Buyer account service" is not used: the
account is a person's, whatever role they take.

### D16 — An exact retry re-signs with the current certificate

The request hash an authority reserves a request under leaves `Market-Account` out, as
it leaves out the audience, which says where a request is addressed and may change
between attempts. The principal is already in the hash, and the account is a fact about
that principal, so the certificate adds nothing to what the request asks. A retry is
re-signed with whatever certificate the CLI holds then — refreshed, the same, or none
(D8) — and the authority verifies what it carries against its own instant on every
arrival, as it does every other authentication input
([`adversarial-design.md`, "A decision about time is made on its authority's clock"](../../../../docs/guidance/engineering/adversarial-design.md#a-decision-about-time-is-made-on-its-authoritys-clock)).
A recorded route's retry is answered from its recorded outcome for the whole retention,
and a re-run route decides again under the current authentication
([`adversarial-design.md`, "A retry is the same request"](../../../../docs/guidance/engineering/adversarial-design.md#a-retry-is-the-same-request)).
The evidence record keeps the certificate each attempt actually carried.

Rejected: the certificate in the hash, which cuts the 24-hour retention of an
account-authenticated write to its certificate's remaining life; verifying a retry's
certificate against its origin, the sender's claim, which a backdated origin would
use to revive any expired certificate; answering a recorded outcome before verifying
the certificate, which accepts an invalid covered field on that path.

### Implementation cadence

Two rounds, each of two sessions, each round reviewed before the next:

- **Round 1, the contracts and the server side.** Session 1, the kits: in
  `kit/identity`, the key thumbprint, certificate verification and its view,
  `Market-Account` in the version 3 profile's four covered lists, the `account` record
  field and evidence verification, the refusal code, and the providers' `store`
  operation; in `kit/authenticated-requests`, the admission core's `account_issuers`,
  its refusal, `Admitted.account`, and the request hash leaving the field out; the
  three other authorities passing no issuers. Session 2, the registry:
  `REGISTRY_ACCOUNT_ISSUERS` and its startup refusals, `admit_write` and its refusals
  on the five write routes, the descriptor's `accountIssuers` and `writeAdmission`, and
  the typed client's certificate source and field.
- **Round 2, the double and the CLI.** Session 1, the double, its controls and the
  contract's test vectors. Session 2, the CLI: the profile store's version 2 and its
  migration, `market login` and `market logout`, the certificate cache with best-effort
  attachment and explained refusals, and the lane scenario.

Round 1 fixes the formats every round 2 piece consumes, so its review catches a format
error before anything is built on it.

## Open Questions

### Q1 — Qualification against the hosted account service

Repository tests and lanes run against the double. Qualifying the CLI login and an
account-granted RFQ write against the hosted account service is blocked on that
service existing; it is revisited once the hosted service reaches a test environment,
when the lanes run against it as the payments helper runs against an external target.

## Verification

Unit tests prove certificate verification against vectors — every refusal check, an
`exp` beyond the bound, a fresh certificate from an issuer 300 seconds ahead at the
minimum bound, a future `iat`, an EIP-191 signer — the key thumbprint, the
version 3 profile's four covered lists with `Market-Account` and a public request
carrying it refused, evidence records keeping an account, the request hash leaving the
account out, the writeback answer's refusals, and the profile store's version 2
validation. Integration tests prove the registry's admission core verifying and
refusing certificates, a storefront refusing one, `admit_write` over every row of
D4's table, the issuer configuration's startup refusals with a lifetime bound below
2100, the descriptor's
`accountIssuers` and `writeAdmission`, an exact retry with a refreshed certificate, and,
against the double, `market login` by both grants over verified TLS with its plain-HTTP
and issuer-mismatch refusals, writeback into a keyring and a secret file, the
reconciliation refusals, an existing profile's refusal, `market profile rotate`
refused, refresh, logout with a failed revocation and with `--local`, an unreachable
issuer with best-effort attachment, and the
profile store's migration. A lane logs a buyer in through the double and makes a
signed read carrying the certificate at the lane's registry under the written-back
key.

## Implementation notes

What the implementation settled beyond the decisions above, with the reasons the
task notes recorded; each is promoted where the record below names.

- **The issuers reach the core at startup (D5, D7, D11).** `AdmissionCore` takes its
  `account_issuers` as entries or as a callable it reads at each admission, so the
  registry binds `REGISTRY_ACCOUNT_ISSUERS` at startup with its signer and replay
  store (`admission.bind(..., account_issuers=...)`), the seam its integration tests
  already took. Passing the settings to the core as it is built would have fixed the
  issuers for the whole process, leaving a test only the core's private attribute to
  vary them. `AccountIssuer` itself refuses a bad entry, so the registry adds only the
  list's shape, the duplicate issuer, the cap of 64 a descriptor states, and the
  entry's name.
- **The chart keys the issuers by URL (D11).** `config.accountIssuers` is a map from
  each issuer URL to its entry, default `{}`, rendered as the JSON list sorted by URL,
  since overlays change it per issuer (`helm.md`, "Key a value that overlays change per
  entry; do not list it"), and the values schema leaves the entries untyped, since the
  chart passes them through and the registry refuses at startup what it does not
  accept. A first version listed and typed them; the section's compliance check found
  both against those rules.
- **The account double's dependencies (D12).** The double depends on the lanes' test
  tooling — `lane-double-controls`, whose routes, rules and fault middleware serve its
  controls, and `arkhai-injected-time`, its lane time — though its own code imports no
  market package and derives `cnf.jkt` with `joserfc`. The controls import the
  mediation kit at module level, so that kit and the kits beneath it, the identity kit
  among them, sit in the double's lock unused; separating the controls' mediation
  models was a change to the controls' design, left as it is.
- **The lane signs in by the device grant (D14).** `e2e_account_login` reaches the
  double only through its typed controls, approving the code `market login --device`
  prints, so no browser and no raw HTTP enter the scenario; the code grant's browser
  step, which the double answers at once with a redirect to the CLI's loopback
  listener, is proven in process. Running the VM lane locally under a change's suffix
  needed an override outside the repository for the lane's bare image tags, host ports
  and anvil's fixed container name; a repository-level way to run a suffixed lane in
  isolation is an unowned gap in the change index ("Closeout decisions" below).
- **The attachment's integration suite reaches a stand-in registry (D8, D14).**
  Composing `core/registry` in `core/buyer`'s environment would bring the registry
  service, its storage and its import-time settings into the buyer's tests, and no
  package composes the registry outside its own. The stand-in signs every answer as the
  registry does and verifies a carried certificate as the admission core does; the
  real registry receiving and verifying the CLI's certificate is the lane's, whose
  stage `03b` breaks the cached certificate's signature and sees the registry refuse
  it before a refreshed one is accepted (review 49's F2, which found that the read's
  success alone proved neither).
- **A profile with no session sends no certificate (D9).** The certificate source reads
  its cache only while the profile has a session, and ending a session nulls the
  reference, removes the cached certificate, then deletes the refresh token, so a
  deletion that fails leaves only an unreferenced token (review 49's F1). That token
  then has no command to delete it, and after `--local` it stays usable at the issuer:
  the pre-closeout review's F1, which the owner deferred as an unowned gap in the
  change index over deriving the session reference beside the key's and ending a
  secret found there.
- **The session keeps the newest refresh token (D9).** A refresh that rotates the
  token stores the new one at the session reference; the double does not rotate, so
  that path is proven at unit level.
- **The keyring locator holds segments (D9).** The keyring provider's entry may hold
  `/`-separated segments, the provider splitting at the first `/`, so D9's
  `arkhai-market/<uuid>/key` and `.../session` are the locators login writes.
- **`EdDSA`'s deprecation (D3, D13).** `joserfc` warns on every sign and verify that
  RFC 9864 deprecates `EdDSA`. The contract fixes `alg` `EdDSA` with Ed25519-only
  pinned keys, so the curve polymorphism RFC 9864 retires cannot arise, and
  `market_identity.accounts` installs one process-wide filter for exactly that
  message; a filter scoped to each call swaps the process's filters and is not safe
  under threads verifying at once. Moving the contract to the fully-specified `Ed25519`
  algorithm is a decision this change does not make, an unowned gap in the change index
  ("Closeout decisions" below).
- **Authlib's httpx integration (D13).** Authlib 1.9 warns on import that its httpx
  integration is deprecated for a newer one, so `AccountServiceClient` imports it only
  when it talks to the account service, and no other `market` command prints the
  warning. Moving to the newer integration before Authlib removes the old is an unowned
  gap in the change index ("Closeout decisions" below).
- **The certificate source is synchronous (D8).** The registry client asks its source
  synchronously in both its sync and async forms; the CLI uses the sync client, and an
  async caller whose source refreshes over the network would block its loop, which no
  caller does.

## Closeout decisions

The owner's decisions on what the implementation's section notes left to closeout.

- **The version 1 migration retires on a schedule.** The profile store's migration
  from version 1 (D9) is a compatibility path under `retiring-compatibility.md`, and
  neither the design nor the plan named its retirement. It retires at the second
  release after the one first carrying it, removing the version 1 reader and
  `ProfileRepository.migrate()` in `market_identity.profiles`, their tests and
  fixtures, and the documents describing them; afterwards `market` refuses a version 1
  store, naming its version and that a `market` of a release carrying the migration
  upgrades it. A row of the release handbook's "Compatibility to retire" records it,
  its first release written when one is cut. Declaring it current behaviour, kept
  indefinitely, was the alternative.
- **`test-compatibility` names every lane double.** Its requirements "Lane double
  controls are typed deterministic steps" and "Every party in a lane shares one lane
  time the scenario sets" said "both doubles", the payments and mediation doubles,
  while the account double (D12) shares the controls contract and is a lane-time party
  in the VM lane. Closeout rewrote both, and that capability's `architecture.md`, to
  name every lane double and the account double's controls, rather than leaving the
  specification describing two doubles.
- **Three gaps are recorded as unowned.** The certificate contract's `EdDSA`, which RFC
  9864 deprecates; Authlib's deprecated httpx integration; and no repository-level way
  to run a suffixed VM lane in isolation — each a row of "Unowned work found by
  `add-buyer-account-login`" in the change index. The account double's controls
  importing the mediation kit stays a choice recorded in "Implementation notes", owed
  by no change.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | `openspec/specs/marketplace-identity/spec.md`, "The buyer CLI logs in to its configured account service over verified TLS" (by the archive's merge); `openspec/specs/marketplace-identity/architecture.md`, "Account login and the account service"; `openspec/specs/marketplace-identity/configuration.md`, "Account login"; `docs/buyer-quickstart.md`, "2. Configure" |
| D2 | `marketplace-identity/spec.md`, "The account service writes back an account's one key" (by the archive's merge); `marketplace-identity/architecture.md`, "Account login and the account service" — custody, what the account service is relied on for, the stated limit, writeback; the limit as an unowned item of Goal 9 in `docs/development/ROADMAP.md` |
| D3 | `marketplace-identity/spec.md`, "An account certificate binds an Ed25519 key to an Arkhai account" (by the archive's merge); `marketplace-identity/architecture.md`, "Account certificates" |
| D4 | `openspec/specs/registry-discovery/spec.md`, "Registry writes are admitted by a fixed rule over write keys and authenticated accounts" (by the archive's merge); `registry-discovery/architecture.md`, "Write admission"; sellers authenticated by account as an unowned item of Goal 9 in `docs/development/ROADMAP.md` |
| D5 | `registry-discovery/spec.md`, "A registry pins the keys of the account issuers it trusts" (by the archive's merge); `registry-discovery/configuration.md`, "Account issuers"; `docs/operator-handbook.md`, "Registry account issuers" |
| D6 | `registry-discovery/spec.md`, "Registry self-description is authority-authenticated" (by the archive's merge); `registry-discovery/architecture.md`, "Self-description boundary"; `docs/development/ARCHITECTURE.md`, "Registry self-description" |
| D7 | `marketplace-identity/spec.md`, "Every authority authenticates the signer's account in its admission core", "Body-bound authenticated request and response version" and "A signed message retained as evidence verifies offline as a record" (by the archive's merge); `marketplace-identity/architecture.md`, "The version 3 request profile", "The admission core", "Account certificates" and "Signed messages retained as evidence" |
| D8 | `marketplace-identity/spec.md`, "The CLI attaches its certificate wherever a registry trusts its issuer" (by the archive's merge); `marketplace-identity/architecture.md`, "Account certificates" |
| D9 | `marketplace-identity/spec.md`, "Login writes the account key into an account-bound profile", "Durable local buyer profiles separate metadata from credentials", "Buyer credential providers are exact and closed" and "Profile rotation retains recoverable principals" (by the archive's merge); `marketplace-identity/architecture.md`, "Local buyer profile boundary" and "Account login and the account service"; `docs/buyer-quickstart.md`, "2. Configure" |
| D10 | `registry-discovery/architecture.md`, "Write admission", as a stated limit |
| D11 | `registry-discovery/configuration.md`, "Account issuers"; `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Kubernetes: ConfigMap and Secret mounting"; `docs/guidance/repository/chart-render-tests.md`, "Where they live and how they run"; the lanes' buyer configuration in `marketplace-identity/configuration.md`, "Account login" |
| D12 | `docs/development/TESTING.md`, "Private Service Dependencies"; `docs/guidance/repository/lane-doubles.md`, "A double mirrors its producer"; `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition" |
| D13 | `marketplace-identity/architecture.md`, "Protocol ownership" |
| D14 | No permanent destination, as the proposal records: it divides proof between this change and `add-buyer-compute-rfqs`, which the tests record; the mounted route's raw calls are described in `registry-discovery/architecture.md`, "Write admission", and the obligation in `add-buyer-compute-rfqs`' design |
| D15 | `docs/development/ARCHITECTURE.md`, "Terms", with "buyer account service" ruled out beside them; the roadmap's Goal 9 renamed to "account service" |
| D16 | `marketplace-identity/spec.md`, "Every authority authenticates the signer's account in its admission core" and "Body-bound authenticated request and response version" (by the archive's merge); `marketplace-identity/architecture.md`, "Exact-retry resolution" |
| Authentication apart from authorization | `docs/guidance/engineering/messaging.md`, "Who signed is authenticated apart from what a signer may do"; its application here in `docs/development/ARCHITECTURE.md`, "Marketplace identity" |
| Compatibility before 1.0.0 | `docs/guidance/repository/package-versions.md`, "Before 1.0.0" |
| Implementation notes | The issuers' binding at startup, `marketplace-identity/architecture.md`, "The admission core"; the chart's keyed value, `registry-discovery/configuration.md`, "Account issuers"; the double's lane, `docs/development/TESTING.md`, "Private Service Dependencies"; the session, cache and locators, `marketplace-identity/architecture.md`, "Local buyer profile boundary" and "Account certificates"; the stranded refresh token as an unowned gap in `openspec/changes/README.md`; the rest, choices recorded here |
| Closeout decisions | The version 1 migration's retirement, `docs/release-handbook.md`, "Compatibility to retire", and `marketplace-identity/architecture.md`, "Local buyer profile boundary"; every lane double named, `openspec/specs/test-compatibility/spec.md`, "Lane double controls are typed deterministic steps" and "Every party in a lane shares one lane time the scenario sets", and `test-compatibility/architecture.md`, "Lane time and the doubles' controls"; the three gaps, `openspec/changes/README.md`, "Unowned work found by `add-buyer-account-login`" |
| Roadmap currency | `docs/development/ROADMAP.md`, "Goal 9": its current state, `add-buyer-account-login`'s open-gap row removed, the custody limit and sellers authenticated by account as unowned items, "buyer account service" renamed |
| Campaign index currency | `openspec/changes/README.md`: this change's row, `in closeout`, its Notes saying what it delivered, its link the archived directory; the campaign's dependency graph unchanged, since the change lands only at archive cleanup; the stranded refresh token and the three gaps above under "Unowned work found by `add-buyer-account-login`" |
