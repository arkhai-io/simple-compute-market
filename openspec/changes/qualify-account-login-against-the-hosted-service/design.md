# Design: qualify-account-login-against-the-hosted-service

## Context

`add-buyer-account-login` gave the buyer CLI a login to the account service and published
the account service contract as `marketplace-identity`'s requirements and the identity
kit's vectors. Everything it proved, it proved against `tools/account-lane-double`, which
mirrors that contract because no producer existed to mirror
([`lane-doubles.md`, "A double mirrors its producer"](../../../docs/guidance/repository/lane-doubles.md#a-double-mirrors-its-producer)).
The VM lane's `e2e_account_login`
(`e2e-tests/tests/e2e/roles/scenarios/vms/test_account_login.py`) programs an account at
the double, runs `market login --device` and approves its code through a control, checks
the account-bound profile, and makes signed listing reads at the lane's registry, one with
the cached certificate's signature broken.

What no run has shown is whether the hosted account service sends what the double sends:
the metadata, both grants, the written-back key, a certificate a registry pinning the
hosted issuer would accept, and the refresh and revocation behaviour; nor that the
account's other clients sign with the same one key. The hosted account service, and a
hosted web client of the same accounts, are outside this repository. Facts about them that
this design relies on, from their own settled designs:

- The hosted web client signs a person's version 3 requests with the account's one key
  through the account service's custody, never holding the key. It obtains no account
  certificate, so its requests carry no `Market-Account` and are admitted under their
  principal alone. The account's UUID is the identity provider's external identifier for
  the same person.
- The hosted account service signs people in through its identity provider and has no
  controls like the double's.
- It rotates the refresh token on every refresh and detects reuse, accepting a superseded
  token only within a short grace; its idle and absolute lifetimes are long.
- It issues certificates exactly 30 minutes long, as the contract requires.
- The web client's version 3 test corpus is generated from the kit build of the SCM
  revision it is deployed with, and the paired services and SCM are deployed together.

Two facts of the code bear on the design. `AccountLogin.login` already makes a refresh
during login, for the writeback token, and keeps the newest refresh token; and the
certificate source (`core_buyer.account_certificates.AccountCertificateSource`) stores a
rotated token, with nothing serializing two processes that refresh at once. The double
issues no new refresh token on refresh, so the CLI's handling of a rotated token is proven
at unit level only.

Only a registry admits a certificate: the storefronts, compute provisioning and the
API-credits service configure no issuers and refuse every one. No authority keeps evidence
of a buyer's request; the registry keeps only listing publications
(`core/registry/src/core_registry/api/listing_routes.py`, `publication_evidence`). The
identity kit verifies a kept version 3 request or response record offline
(`market_identity.evidence`, `verify_request_evidence` and `verify_response_evidence`).

The newest release, `marketplace-v0.4.0`, carries neither version 3 requests nor account
login, so nothing this change alters has been deployed, and before 1.0.0 no interface owes
compatibility ([`package-versions.md`, "Before 1.0.0"](../../../docs/guidance/repository/package-versions.md#before-100)).

## Decisions

### D1 — The hosted login is verified in the live verification form

The live scenario, `e2e_account_login_live`, is an external-topology scenario in the live
verification form
([`system-tests.md`, "Locally verifiable and external-topology scenarios"](../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)),
extending `e2e_account_login`. The lane already proves the market's side of the login:
the CLI's handling of what the account service answers and the registry's verification of
a certificate. What remains unproven is only whether the hosted account service, and the
hosted web client's signature, behave as the double did when the lane ran. So each
observation gives the producer the input the lane twin gives the double, made by this
repository's own client code, and compares the output through one assertion the two
modules share, and no stage the twin runs after that output runs live:

| Input | Output compared |
|---|---|
| `market login`, by the authorization code grant (D6) and by the device grant (D4) | the account-bound profile, the written-back key, and the certificate |
| a refresh through the CLI's certificate source (D3) | a new certificate and a rotated refresh token; the superseded token refused once the grace has passed |
| `market logout` (D8) | the revoked refresh token refused |
| the web client's signed request (D5) | its verification under the CLI's principal, and a signed 2xx answer from the authority the run names to a request of its ID, paired with it by the topology |

The login assertion reads the exact market certificate returned by the CLI's sign-in
grant from the account profile's owner-only XDG certificate cache. After reconciling
the written-back key and storing the session, login writes that certificate to the
existing disposable cache on a best-effort basis. The assertion reads the cache
immediately after each login, starting with no cached certificate for that login.
A missing entry fails the assertion. A later refresh would present a different
grant's certificate and cannot establish this observation.

The certificate is compared exactly on `typ` (`at+jwt`), `alg` (`EdDSA`), `iss` (the
configured issuer), `aud` (`urn:arkhai:market`) and `sub` (the test account); by relation
on `cnf.jkt`, the written-back key's thumbprint, and `exp − iat`, 1800 seconds; and not at
all on `kid`, `jti` and `client_id`. It is verified with `verify_account_certificate` —
the verifier the registry's admission core runs — against the issuer entry the
deployment's registries pin, given to the run as a setting (D11). Login itself refuses
metadata naming another issuer or an endpoint that is not `https` and verified, so a login
made with no CA bundle shows the metadata and TLS hold.

No registry stage runs live: the registry's admission of a certificate is the market's own
code, proven in the lane, and whether a deployment's registry pins the right key is that
deployment's configuration, not the producer's behaviour.

Rejected: the complete form, running every lane stage to its end against the hosted
service and a registry pinning it, which would re-prove the registry's verification
already proven in the lane, at the cost of a registry in the topology; running both forms,
which proves overlapping paths twice.

### D2 — The change pauses at live verification; the run uses one SCM revision and names no release

The change ships the live module, the contract's rotation (D3), the double's rotation, the
CLI's serialized refresh, and the lane twin's new stages, which run on every pipeline run.
It then pauses at live verification, before pre-closeout. An external coordinator deploys
a topology meeting the module's requirements — the hosted account service, the hosted web
client and this repository's services, deployed together in the development environment
— runs the module there, and commits a sanitized summary to this change (D13), which this
change evaluates.

The run uses one SCM revision throughout, whatever revision the deployment puts in the
development environment, a branch's included: the SCM services deployed there, the `market`
CLI under test, installed from that revision's wheels as the live modules install it, and
the kit build the web client's version 3 corpus is generated from. It is labelled
`SOURCE_REVISION`. The module cannot check the corpus's revision, so that is a topology
requirement; the account service's and the web client's builds are labelled by opaque
identifiers. No release candidate and no release is named: the change cuts none
(the workflow's "A change cuts no release").

Every observation is required: the code-grant login, the device-grant login, rotation,
logout and the web client. An unproven observation holds the change at live verification
for the deployment to meet the requirement it names. A failed comparison is the producer
emitting something other than the contract's output: it is reported to the producer, and
the change returns to design with the evidence. No fallback is written in advance.

Rejected: closing out once the module is built and lane-proven, with the live run owed to
Goal 9, which moves the MVP's gate from the dependency `add-buyer-compute-rfqs` holds into
roadmap prose nothing enforces and leaves a failed comparison no change to return to;
binding the run to a loaded release candidate, which needs `dev` merged to `main` and a
release step the change does not own, for nothing a labelled revision does not record.

### D3 — The account service rotates refresh tokens, and the double and the CLI follow

The account service contract gains an obligation: on every refresh grant the account
service MUST issue a new refresh token (RFC 9700's rotation for a public client); it MAY
accept the token that new one superseded within a grace it fixes; it MUST refuse a
superseded token with `invalid_grant` once that grace has passed; and it MAY then revoke
every token of the session. The contract names no grace: its length is the service's, and
a run reads it from the topology. A refresh's answer then carries the token:

```json
{"access_token": "eyJ0eXAiOiJhdCtqd3Qi…", "token_type": "Bearer", "expires_in": 1800,
 "refresh_token": "rt_Q3b9…"}
```

and a superseded token presented after the grace is answered
`400 {"error": "invalid_grant"}`. The CLI already keeps a refresh token a refresh returns,
so no reader is affected.

`tools/account-lane-double` rotates on every refresh, accepts a superseded token within a
grace its configuration states, and past it refuses the token `invalid_grant` and revokes
every token of the session — the strict reading, so the CLI is proven against the worst
the contract admits.

The CLI serializes its refreshes per profile: it holds an exclusive lock on the profile's
session across reading the refresh token, refreshing, and storing what the refresh
returned, in the certificate source and in login's writeback refresh, and, having taken
the lock, reads the session and the certificate cache again, so a process that waited uses
the certificate the other obtained rather than presenting the token it superseded.
Without it, two `market` processes refreshing at once present one token, and whichever
stores last can leave a superseded token, which the next refresh past the grace presents
as reuse, ending the session. This is a defect rotation with reuse detection exposes,
small and understood, fixed here
(the workflow's "Defects found during a change").

Login holds the same profile session lock while writing the session and caching the
sign-in certificate (D1). A first login takes the lock before publishing the profile
so a command that discovers it can refresh only after the cache write. Login succeeds
if the cache cannot be written. A subsequent command can obtain a certificate from
the stored session. The rotation stages clear the disposable cache to require a
refresh through the certificate source at each step.

The lane twin gains the rotation stages, shared with the live module: a refresh stores a
new token; the next refresh succeeds with it; and the superseded token, presented through
the CLI's own client once the grace has passed, is refused `invalid_grant`. The instant
past the grace is the `iat` of the certificate the rotating refresh issued, plus the
grace, plus one second: that certificate is the access token of the very grant that
rotated the token, a record the issuer signs as the effect of the scenario's own request,
verified against the pinned issuer entry, so a stage reaches the instant through
`LaneTime.reach` as one an authority recorded (`recorded_by_authority`) — lane time in the
lane, where the double stamps `iat` with lane time, and live a bounded wall-clock wait
([`system-tests.md`, "Time a test does not control"](../../../docs/guidance/engineering/system-tests.md#time-a-test-does-not-control)).
The second covers `iat`'s truncation to whole seconds and the grant's own processing
(design review 10 F2: the instant the harness received the answer is neither one an
agreement fixes nor one an authority recorded, so the wall-time helper would skip it).

The rotation stages and the superseded-token probe run on the session the code-grant
login opens, before the device-grant login (D6), and logout runs on the session the
device-grant login opens (D8). Each probe needs a session the other has not ended: reuse
detection may revoke every token of the probed session, so a logout after it on the same
session would see its token refused whatever its revocation did, which answers `200`
regardless (RFC 7009); and a logout before the probe would make the superseded token's
refusal trivial (design review 10 F1).

Rejected: the contract permitting rotation without requiring it, which loosens what the
double proves while the hosted service rotates anyway; the contract staying silent and
rotation observed live alone, which leaves the double unlike its producer and the live
observation no twin expectation to share; dropping the observation, which leaves the
rotation path proven at unit level and the concurrent-refresh defect unfound; the CLI's
lock as a change of its own, since the rotation this change obliges is what makes it
necessary and the lane's rotation stage proves it.

### D4 — A topology approval policy approves the test client's device codes

A person's approval reaches the live scenario only through a policy the topology applies
([`system-tests.md`](../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)).
The topology approves every device authorization requested by a dedicated test client,
registered in the development environment only, as the dedicated test account, without
any action of the scenario, through the same approval path a person's sign-in reaches, so
the tokens are those a person's approval yields, and within a bound the run states; no
other client's device authorizations are approved this way. The scenario runs
`market login --device` under that client, reads and logs the user code it prints, and
lets the CLI's polling receive the tokens. It holds no account credential, only the test
account's subject and the test client's id. A login not approved within the bound is a
blocked skip naming the approval policy, so the observation is unproven. How the policy is
realised — a watcher calling a development-only route of the account service, or the
identity provider's sign-in of a test user — is the deployment's, and the scenario calls
neither.

In the lane twin the approval through the double's control becomes a stage declared only
where the double runs (D10).

Rejected: the scenario calling a development-only approval route with the user code,
which makes it depend on an endpoint outside the published contract and carry a credential
for the hosted service's private interface
([`test-doubles.md`, "A double mirrors its producer"](../../../docs/guidance/engineering/test-doubles.md#a-double-mirrors-its-producer)),
or else puts a test control in the hosted service's public contract; the scenario signing
in as a test user through the identity provider and completing the verification page,
which names an upstream sign-in method the market names nowhere and puts account
credentials in the run; an operator approving by hand, which no unattended run can wait
on.

### D5 — The web client's request is observed as signed records verified offline

The web client carries no certificate, so "one account across clients" is two facts: a
version 3 request the web client signs for the test account verifies under the same
principal as the CLI's written-back key; and the CLI certificate's `sub` is the account
the web client acts for. The second is the login assertion's `sub` equal to
`ACCOUNT.SUBJECT`, which the topology states is the account the web client acts for. The
first is observed from a file the topology hands the run, named by
`ACCOUNT.WEB_CLIENT_EVIDENCE`: a request the web client signed and the market authority's
signed answer to it, each kept as the identity kit keeps a version 3 record, beside its
exact body, as the registry keeps a publication:

```json
{
  "format": "arkhai.e2e.web-client-request.v1",
  "request": {
    "body_base64": "",
    "record": {
      "protocol": "<the version 3 request profile>",
      "principal": "ed25519:9mQ3vX2kq8sJdLr0aYbWcZtNeHf1uGpRiOxTyEwKjVs",
      "role": "buyer", "method": "GET", "query": "?limit=5",
      "operation": "registry.listings.list",
      "request_id": "01JF3K7Q2W9X8Y6Z5A4B3C2D1E",
      "timestamp": 1796300000, "origin": 1796300000,
      "audience": ["<the registry's principal>"],
      "proof": "q7Yc…"
    }
  },
  "response": {
    "body_base64": "eyJsaXN0aW5ncyI6W119",
    "record": {
      "protocol": "<the version 3 response profile>",
      "principal": "<the registry's principal>",
      "status": 200, "method": "GET", "operation": "registry.listings.list",
      "request_id": "01JF3K7Q2W9X8Y6Z5A4B3C2D1E",
      "timestamp": 1796300001, "proof": "Lm2p…"
    }
  }
}
```

The stage verifies the request with `verify_request_evidence`, trusting exactly the CLI's
written-back principal, expecting role `buyer`, and requires its record to carry no
`account`; and verifies the answer with `verify_response_evidence`, trusting exactly the
authority the run names, `ACCOUNT.WEB_CLIENT_AUTHORITY`, which must be among the request's
audience, requiring a 2xx status and the request's request ID. The answer is trusted under
the run's setting, never the request's own audience, which the web client chose. The
account's key never rotates before devices hold their own keys, so a record made earlier
in the deployment compares the same way.

This proves that the custody signer uses the key the service wrote back and that the web
client's signature verifies under the revision's kit (D2). The answer shows that the
authority the run names answered 2xx a request bearing that request ID, method and
operation; that it is the answer to this very request — that the request passed the
audience, freshness and replay checks offline verification skips — is the topology's
attestation, a topology requirement as `ACCOUNT.SUBJECT`'s account is. A version 3
response signs the answered request's method, operation, resource and request ID but
nothing of its principal, proof or digest, so the run cannot bind the two itself (design
review 10 F3). No lane has a double of the web client, so this observation is the live
module's alone (D10). A missing or unreadable file, or one of another `format`, is a
blocked skip naming the requirement; a request verifying under another principal or
carrying an `account`, or an answer that does not verify or is not a 2xx, fails the
observation.

Rejected: the request record alone, which leaves unshown that any deployed authority
answered it; a trusted capture seam recording the answer from the same exchange, which
binds them at the cost of a contract with the web client; the authority's signed response
binding a digest of the request, a change of the version 3 protocol at every authority —
both out of proportion to what the qualification needs, the one key the custody signer
uses, which the request alone proves; the web client's
own unsigned report, which proves only what it says; the scenario driving the web client
through its interface, which brings that interface's knowledge and a browser into this
repository; an authority keeping evidence of buyers' requests for the run to read, which is
production retention of every buyer's requests built for a test.

### D6 — The code grant's browser step is observed live

`market login` with no flag, the login most buyers take, uses the authorization code grant
with PKCE S256, `resource` indicators, a `state`, and a loopback redirect on any port. The
double assumes the hosted authorization server accepts all of them, which hosted
authorization servers commonly differ on and the device grant exercises none of. So the
approval policy of D4 also covers the authorization endpoint: an authorization request
from the test client signs the test account in at once and redirects to the request's
loopback URI with the code and the state, through the issuance a person's sign-in reaches,
serving no page. Both modules run `market login` with the `BROWSER` environment variable
naming a harness command that requests the URL and follows its redirects to the CLI's
loopback listener; Python's `webbrowser`, which the CLI opens the browser through, reads
it first, so nothing for testing ships in the CLI. The code-grant stage runs first, against
a fresh state directory, and its session carries the rotation stages (D3). The
device-grant login of the same account opens a fresh session and replaces its refresh
token at the existing reference. It writes its own grant certificate to the same
disposable cache and leaves the profile metadata and key unchanged. The shared assertion
checks each grant's own certificate as D1 describes.

Rejected: leaving the browser step proven in process against the double, which leaves the
default login's interoperability unobserved until a buyer meets it; observing it live but
allowing it to stay unproven, since the MVP waits on the CLI's login and for most buyers
that is this grant.

### D7 — No unpinned-issuer refusal is observed live

A registry's refusal of a certificate from an issuer it does not pin compares the
certificate's `iss` with the issuers it configures. That is the market's own logic, proven
by vectors at unit level and on composed authorities at integration level, and nothing of
the hosted service bears on it beyond `iss`, which the login assertion compares exactly.

Rejected: observing it at a storefront, which trusts no issuer, through a request the CLI
never makes; observing it at a second registry pinning nothing, which adds a service to the
topology for the same proof.

### D8 — Logout and the revoked token's refusal run in both modules

A shared stage copies the stored refresh token from the profile's session secret, runs
`market logout`, and asserts it exits 0, the session reference becomes `null`, and the key
and the account binding remain; it then presents the copied token through the CLI's own
client code, `AccountServiceClient.access_token`, and asserts a refusal naming
`invalid_grant`. It runs on the session the device-grant login opened, which no reuse
probe has touched (D3), so the refusal is logout's revocation; that login's own writeback
refresh showed the session live, and no probe before logout is made, since presenting the
token would rotate it and leave the copy superseded.

Rejected: probing with raw HTTP, since the input the form asks for is the repository's own
client code; leaving the refusal out.

### D9 — The test account is the deployment's, and nothing is reset between runs

The test account is signed up and used through the web client by the deployment before a
run; the scenario signs nobody up. Each run's CLI state is a fresh temporary home and the
account's key is stable by contract, so nothing is reset at the account. A run's
device-grant session ends at its logout; its code-grant session ends at the reuse probe
where the service revokes the session on reuse, and otherwise lapses under the service's
lifetimes, since a repeated login replaces the stored token without revoking the one
before. Those sessions, and any a run failing before logout leaves, the caller may revoke,
and the next run does not need revoked.

Rejected: a reset step in the scenario, which needs knowledge only the account service
holds, while the account's key must not change.

### D10 — The stages are shared at the producer's output, split at the double's controls

The stages move into one helper module, `account_login_stages`, beside the other stage helpers
under `e2e-tests/tests/e2e/roles/helpers/`, which both modules import, as `compute_deal_stages.py` is shared. Programming the account
and approving through the double's control are stages declared only in the lane twin
([`test-doubles.md`, "Shared stages never depend on a double"](../../../docs/guidance/engineering/test-doubles.md#shared-stages-never-depend-on-a-double)).
The shared login assertion, in `producer_assertions.py` beside the live modules' others,
replaces the twin's comparison with the key the double's control returned: the profile is
bound to the issuer and the subject, its key reconciles with the certificate's `sub` and
`cnf.jkt`, the claims compare as D1 lists, and the certificate verifies against the issuer
entry. No `market` command refreshes without a registry, so the refresh (D3) is made in the
harness's process through the CLI's own `AccountCertificateSource`, pointed at the buyer's
home. The twin's registry stages — the descriptor read, the signed reads and the broken
certificate refused — stay the lane's alone.

### D11 — Run settings and provenance

The runner's `ACCOUNT` section, which the VM lane's profile already holds (`ISSUER`,
`CLIENT_ID`, `CA_BUNDLE_PATH`, `CONTROL_TOKEN`), gains:

| Setting | Holds |
|---|---|
| `SUBJECT` | The test account's UUID; live only, since the lane programs a fresh account |
| `REFRESH_REUSE_GRACE_SECONDS` | The account service's reuse grace; the lane states its double's |
| `ISSUER_ENTRY` | The issuer entry the deployment's registries pin, in `REGISTRY_ACCOUNT_ISSUERS`' entry form; the lane restates its registry profile's, held to it by a test as every lane restatement is |
| `WEB_CLIENT_EVIDENCE` | The path of D5's file; live only |
| `WEB_CLIENT_AUTHORITY` | The complete principal of the market authority the web client's request addresses; live only |
| `PROXY_URL` | Where the issuer's origin resolves only inside the topology, as `MEDIATION.PROXY_URL` serves the dispute authority |

A live run sets no `CA_BUNDLE_PATH`, so the buyer's `[Account]` trusts the system roots,
and no `CONTROL_TOKEN`. The module's provenance, in the `LIVE` section, is
`SOURCE_REVISION`, `TARGET_ALIAS`, `ACCOUNT_SERVICE_REVISION` and `WEB_CLIENT_REVISION`,
the last two opaque labels; its approval bound is `LIVE.POLL_BOUND_SECONDS`. A missing
provenance setting is a blocked skip naming it, and a missing required setting fails the
module naming it, as the live modules do.

### D12 — Where the requirements land

`marketplace-identity` gains the account service's rotation obligation, the CLI's
serialized refresh (D3), and login's best-effort cache write (D1).
`test-compatibility` gains the lane account login, with its
code-grant, rotation and logout stages and the double's rotation, and the live
verification of the account login with its observations. Each live module's topology
requirements are prose beside its description in `e2e-tests/README.md`, "Live
verification", naming no infrastructure
([`test-compatibility`, "Each live verification scenario states its topology requirements"](../../specs/test-compatibility/spec.md#requirement-each-live-verification-scenario-states-its-topology-requirements)):
the approval policy for both grants (D4, D6), the issuer entry, the test account and the
test client, the one SCM revision (D2), the web client's evidence file with its answer the
authority's answer to its request (D5), and the grace.
`TESTING.md`'s "Live verification" and "Private Service Dependencies" and the double's
README describe the result.

### D13 — The evidence is the coordinator's sanitized summary in the change

The coordinator commits a sanitized summary under `docs/attachments/`, in a directory named for
this change: each observation —
the code-grant login, the device-grant login, rotation, logout, the web client — made,
failed or unproven naming what a skipped stage lacked, with D11's provenance and the
identifiers each stage logged. It names no hostname, private repository or private commit,
and raw logs and records stay in the coordinator's storage
([`system-tests.md`](../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)).

### D14 — The roadmap and the index name this change as the qualification

Goal 9's open gaps gain a row owned by this change — the login is unqualified against the
hosted account service — and its "Done when" names this change's live evidence in place of
"blocked on that service". The index row's acceptance boundary is D1's observations
against a topology the deployment prepares.

### D15 — Implementation cadence

Two rounds, each reviewed before the next:

- **Round 1, the contract, the double, the CLI and the lane twin**, two sessions. Session
  1: the `marketplace-identity` delta and the double's rotation, grace and revocation of
  the session on reuse, with its suite cases and README. Session 2: the CLI's per-profile
  refresh lock, with an integration test of two refreshes at once; the shared stage module
  and the shared assertion; the harness `BROWSER` command; and the lane twin's code-grant,
  rotation and logout stages, with the lane profile's new `ACCOUNT` settings. Its review
  includes the VM lane's run.
- **Round 2, the live module**, one session: `e2e_account_login_live`, its settings and the
  checks it makes before its first stage, its topology prose in `e2e-tests/README.md`, and
  `TESTING.md`. The change then pauses for the coordinator's evidence before pre-closeout
  (D2).

The topology prose in `e2e-tests/README.md` lands in round 2, since the coordinator reads it
before the run; `TESTING.md`'s description of the result is written at closeout's promotion,
where the workflow places promotion, once the evidence it describes exists. The pause is
implemented as a section of its own, receiving and evaluating the summary, after round 2.

Round 1 fixes the stages and the assertion the live module consumes, so its review catches
an error in them while only the lane uses them; it is also the only round changing a
production package.

## Open Questions

None. Whether the hosted web client should ever obtain account certificates, for writes a
route grants to accounts such as an RFQ posted from the web, is outside this change
(proposal, "Non-goals"); the MVP posts RFQs from the CLI.
