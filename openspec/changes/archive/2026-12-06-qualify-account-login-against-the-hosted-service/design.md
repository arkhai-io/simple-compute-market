# Design: qualify-account-login-against-the-hosted-service

## Context

`add-buyer-account-login` gave the buyer CLI a login to the account service and published
the account service contract as `marketplace-identity`'s requirements and the identity
kit's vectors. Everything it proved, it proved against `tools/account-lane-double`, which
mirrored that contract because no producer then existed to mirror
([`lane-doubles.md`, "A double mirrors its producer"](../../../../docs/guidance/repository/lane-doubles.md#a-double-mirrors-its-producer));
the hosted account service now exists, and where its behaviour is known the double mirrors it (D16).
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
- It rotates the refresh token on every refresh and detects reuse. It accepts no
  superseded token: within a short grace it refuses one `invalid_grant` and revokes
  nothing, and past the grace it refuses it and revokes the session's tokens. Its
  idle and absolute lifetimes are long.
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
compatibility ([`package-versions.md`, "Before 1.0.0"](../../../../docs/guidance/repository/package-versions.md#before-100)).

## Decisions

### D1 — The hosted login is verified in the live verification form

The live scenario, `e2e_account_login_live`, is an external-topology scenario in the live
verification form
([`system-tests.md`, "Locally verifiable and external-topology scenarios"](../../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)),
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
| a refresh through the CLI's certificate source (D3) | a new certificate and a rotated refresh token; once the grace has passed, the superseded token refused and the session revoked |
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

This change's run did not meet the one revision, and the owner admitted it under this
decision (workflow log seq 68). The development environment's SCM services ran
`9755d0778`, the `dev` revision this branch merges, and the web client's corpus was
generated from kit wheels byte-identical to that revision's builds; the `market` CLI came
from `4e43ccb93`, this branch's merge of it. Outside `openspec/`, `docs/`, `e2e-tests/` and
`tools/`, the two differ only in `core/buyer`, the CLI and its tests; lockfiles; the
bare-metal buyer's version and `arkhai-core-buyer` floor; one VM storefront integration
test; and the root `Makefile`'s e2e target. None is code a deployed service runs, and
`kit/identity` and `kit/authenticated-requests`, from which the corpus is generated, are
unchanged between them, so the services the run observed and the corpus it verified are
those the source revision would deploy and generate. The summary records the difference
([`live-verification.md`](../../../../docs/attachments/qualify-account-login-against-the-hosted-service/live-verification.md)).
The topology requirement stays one revision: the admission rests on that file-by-file
comparison, which a stated allowance could not carry to a later run.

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
service MUST issue a new refresh token (RFC 9700's rotation for a public client); it MUST
refuse a refresh token that a newer one superseded with `invalid_grant`, at any time; when
a superseded token is presented after a reuse grace it fixes, which runs from the refresh
that superseded it, it MUST revoke the session's refresh token and every access token the
account service itself checks, such as the writeback token; and it MAY revoke them on a
reuse within the grace. A market certificate the session already issued stays valid at a
verifier until its `exp`, since a verifier checks it offline and consults no revocation
(design review 30 F2): reuse detection ends the session, not certificates already issued,
which live at most 30 minutes. The contract names no grace: its length is the service's,
and a run reads it from the topology. A refresh's answer then carries the token:

```json
{"access_token": "eyJ0eXAiOiJhdCtqd3Qi…", "token_type": "Bearer", "expires_in": 1800,
 "refresh_token": "rt_Q3b9…"}
```

and a superseded token is answered `400 {"error": "invalid_grant"}`, within the grace or
past it. This is RFC 9700's rotation, which revokes the active token when a superseded
one is presented (RFC 9700 §4.14.2), with a grace before that revocation: a reuse within
it is taken for a benign race and ends nothing. The CLI already keeps a refresh token a
refresh returns, so no reader is affected.

`tools/account-lane-double` mirrors the hosted account service's handling of a superseded
token (D16): it refuses one at any time, revokes the session when one is presented past
its configured grace, and revokes nothing within it.

The CLI serializes its refreshes per profile: it holds an exclusive lock on the profile's
session across reading the refresh token, refreshing, and storing what the refresh
returned, in the certificate source and in login's writeback refresh, and, having taken
the lock, reads the session and the certificate cache again, so a process that waited uses
the certificate the other obtained rather than presenting the token it superseded.
Without it, two `market` processes refreshing at once present one token: one is answered,
and the other is refused, so its command sends without a certificate and tells a buyer
whose session is live to run `market login`; and a process presenting that token after the
grace ends the session. This is a defect rotation with reuse detection exposes, small and
understood, fixed here
(the workflow's "Defects found during a change").

When the refresh token a refresh returned cannot be stored, the CLI still sends the
certificate that refresh returned for the command, and warns, naming the issuer, that the
session was not kept and `market login` is needed (design review 30 F3). The session is
lost locally whatever the CLI does: the only copy of the current token is the process's.
The superseded token left in the store is refused at the next refresh, whose command sends
without a certificate and names the remedy; presented past the grace, it revokes a session
no one can use, which ends nothing the buyer holds. Today's warning, to log in "if later
commands send no account certificate", is reworded, since under rotation they will not.
Rejected: failing the acquisition and invalidating the local session, which refuses a
certificate the service issued for no gain and relies on the store that just failed;
sending the certificate and marking the session unusable, which needs a durable failure
state in that same store.

Login holds the same profile session lock while writing the session and caching the
sign-in certificate (D1). A first login takes the lock before publishing the profile
so a command that discovers it can refresh only after the cache write. Login succeeds
if the cache cannot be written. A subsequent command can obtain a certificate from
the stored session. The rotation stages clear the disposable cache to require a
refresh through the certificate source at each step.

The lane twin gains the rotation stages, shared with the live module: a refresh stores a
new token; the next refresh succeeds with it, which shows it presented the stored
replacement, since the account service refuses the token that replacement superseded; and,
once the grace has passed, the superseded token is presented through the CLI's own client
and refused `invalid_grant`, and then the session's current token — the one the second
refresh stored, read from the profile — is presented and refused `invalid_grant` too,
showing the reuse revoked the session. The superseded token is presented first: presenting
the current token first would rotate it. The instant past the grace is the `iat` of the
certificate the rotating refresh issued, plus the grace, plus the clock bound, plus one
second: that certificate is the access token of the very grant that rotated the token, a
record the issuer signs as the effect of the scenario's own request, verified against the
pinned issuer entry, so a stage reaches the instant through `LaneTime.reach` as one an
authority recorded (`recorded_by_authority`) — lane time in the lane, where the double
stamps `iat` with lane time, and live a bounded wall-clock wait
([`system-tests.md`, "Time a test does not control"](../../../../docs/guidance/engineering/system-tests.md#time-a-test-does-not-control)).
The certificate and the replacement token are issued in one answer to that grant, from
which the contract runs the grace, so `iat` marks the supersession to within the grant's
own processing; the second covers that and `iat`'s truncation to whole seconds (design
review 10 F2: the instant the harness received the answer is neither one an agreement
fixes nor one an authority recorded, so the wall-time helper would skip it). The issuer
decides the grace on its clock and the runner waits on its own, so the run's safety rests
on the issuer's clock having passed the instant: the topology states how far the account
service's clock may trail the runner's, `ACCOUNT.CLOCK_BOUND_SECONDS` (D11), and the
runner waits that bound out
([`adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers the difference"](../../../../docs/guidance/engineering/adversarial-design.md#where-two-clocks-must-agree-the-party-that-depends-on-it-covers-the-difference);
design review 30 F1). Without it, an issuer a few seconds behind the runner would still be
within its grace at the probe, refuse without revoking, and accept the current token, and
a compliant service would fail the observation. The lane states a bound of 0, the double
running on lane time. The live wait's bound must exceed the topology's grace plus the clock
bound plus that second.

The rotation stages and the superseded-token probe run on the session the code-grant
login opens, before the device-grant login (D6), and logout runs on the session the
device-grant login opens (D8). Each probe needs a session the other has not ended: the
reuse probe revokes every token of the probed session, so a logout after it on the same
session would see its token refused whatever its revocation did, which answers `200`
regardless (RFC 7009); and a logout before the probe would make both refusals trivial
(design review 10 F1).

Rejected: the contract admitting acceptance of a superseded token within the grace and
making revocation optional, as it first read, which the hosted service meets but which
leaves the grace's wait observing nothing an immediate probe would not, and reuse
detection, which the proposal names as unproven, unobserved live; the contract obliging
refusal at any time with revocation optional and the probe made at once, with no wait,
which drops the grace from the run but proves revocation on reuse only in the double's
suite; timing the grace as an interval on the runner's monotonic clock from receipt of the
rotating refresh's answer, which needs no clock bound but a third kind of instant the
wall-time rule does not admit (design review 30 F1); a signed supersession instant compared
with a reading of the issuer's clock, which changes the producer's interface for a
qualification; obliging the service not to revoke within the grace and probing both sides of it,
which obliges a leniency the CLI never relies on, since its lock keeps it from presenting
a superseded token; a recording client in the rotation stage to observe which token the
second refresh presented (implementation review 19 F1), which the double's refusal of a
superseded token makes unnecessary; the contract permitting rotation without requiring it,
which loosens what the double proves while the hosted service rotates anyway; the contract
staying silent and rotation observed live alone, which leaves the double unlike its
producer and the live observation no twin expectation to share; dropping the observation,
which leaves the rotation path proven at unit level and the concurrent-refresh defect
unfound; the CLI's lock as a change of its own, since the rotation this change obliges is
what makes it necessary and the lane's rotation stage proves it.

### D4 — A topology approval policy approves the test client's device codes

A person's approval reaches the live scenario only through a policy the topology applies
([`system-tests.md`](../../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)).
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
([`test-doubles.md`, "A double mirrors its producer"](../../../../docs/guidance/engineering/test-doubles.md#a-double-mirrors-its-producer)),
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
      "role": "buyer", "method": "GET", "query": "?limit=1",
      "operation": "listing.list",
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
      "status": 200, "method": "GET", "operation": "listing.list",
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
device-grant session ends at its logout, and its code-grant session at the reuse probe,
where the contract obliges the service to revoke the session (D3). A run failing before
either leaves its sessions to lapse under the service's lifetimes, since a repeated login
replaces the stored token without revoking the one before; the caller may revoke them, and
the next run does not need them revoked.

Rejected: a reset step in the scenario, which needs knowledge only the account service
holds, while the account's key must not change.

### D10 — The stages are shared at the producer's output, split at the double's controls

The stages move into one helper module, `account_login_stages`, beside the other stage helpers
under `e2e-tests/tests/e2e/roles/helpers/`, which both modules import, as `compute_deal_stages.py` is shared. Programming the account
and approving through the double's control are stages declared only in the lane twin
([`test-doubles.md`, "Shared stages never depend on a double"](../../../../docs/guidance/engineering/test-doubles.md#shared-stages-never-depend-on-a-double)).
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
| `CLOCK_BOUND_SECONDS` | How far the account service's clock may trail the runner's, which the reuse probe waits out (D3); the lane states 0 |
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

`marketplace-identity` gains the account service's rotation obligation — a superseded
token refused at any time, and the session revoked on its reuse past the grace, a
certificate already issued surviving to its `exp` — the CLI's serialized refresh and its
handling of a rotated token it cannot store (D3), and login's best-effort cache write (D1).
`test-compatibility` gains the lane account login, with its
code-grant, rotation and logout stages, the reuse probe's revocation, and the double's
handling of a superseded token (D16), and the live
verification of the account login with its observations. Each live module's topology
requirements are prose beside its description in `e2e-tests/README.md`, "Live
verification", naming no infrastructure
([`test-compatibility`, "Each live verification scenario states its topology requirements"](../../../specs/test-compatibility/spec.md#requirement-each-live-verification-scenario-states-its-topology-requirements)):
the approval policy for both grants (D4, D6), the issuer entry, the test account and the
test client, the one SCM revision (D2), the web client's evidence file with its answer the
authority's answer to its request (D5), the grace, and the clock bound (D3).
`TESTING.md`'s "Live verification" and "Private Service Dependencies" and the double's
README describe the result, and `lane-doubles.md` and the double's README state the
double's basis (D17).

### D13 — The evidence is the coordinator's sanitized summary in the change

The coordinator commits a sanitized summary under `docs/attachments/`, in a directory named for
this change: each observation —
the code-grant login, the device-grant login, rotation, logout, the web client — made,
failed or unproven naming what a skipped stage lacked, with D11's provenance. Each
observation is stated as the relation its comparison proved — the certificate's subject
the run's `ACCOUNT.SUBJECT`, the web client's request verifying under exactly the CLI's
written-back principal — never by the account identifiers the stages log: the subject,
the account's principal and an authority's principal stay in the coordinator's storage
with the logs ([`repository-content.md`, "In a public repository"](../../../../docs/guidance/engineering/repository-content.md#in-a-public-repository)).
It names no hostname, private repository or private commit, and raw logs and records stay
in the coordinator's storage
([`system-tests.md`](../../../../docs/guidance/engineering/system-tests.md#locally-verifiable-and-external-topology-scenarios)).

### D14 — The roadmap and the index name this change as the qualification

Goal 9's open gaps gain a row owned by this change — the login is unqualified against the
hosted account service — and its "Done when" names this change's live evidence in place of
"blocked on that service". The index row's acceptance boundary is D1's observations
against a topology the deployment prepares.

### D15 — Implementation cadence

Two rounds, each reviewed before the next:

- **Round 1, the contract, the double, the CLI and the lane twin**, two sessions,
  implemented and reviewed. Session 1: the `marketplace-identity` delta and the double's
  rotation and grace, with its suite cases and README. Session 2: the CLI's per-profile
  refresh lock, with an integration test of two refreshes at once; the shared stage module
  and the shared assertion; the harness `BROWSER` command; and the lane twin's code-grant,
  rotation and logout stages, with the lane profile's new `ACCOUNT` settings. Its review
  included the VM lane's run.
- **Round 2, the returned work and the live module**, two sessions, reviewed as one round
  with the VM lane's run. Session 1, the work implementation review 19 returned: the
  double's refusal of a superseded token and the session's revocation past the grace (D16),
  with its suite cases, its README's basis (D17), and the buyer integration tests' counts;
  the reuse probe's revocation assertion in the shared stages (D3); and the harness's
  integration level, with the browser's real-server tests moved to it (D18). Session 2:
  `e2e_account_login_live`, its settings and the checks it makes before its first stage,
  and its topology prose in `e2e-tests/README.md`. The change then pauses for the
  coordinator's evidence before pre-closeout (D2).

The topology prose in `e2e-tests/README.md` lands in round 2, since the coordinator reads it
before the run; `TESTING.md`'s description of the result, and `lane-doubles.md`'s statement
of the account double's basis (D17), are written at closeout's promotion, where the
workflow places promotion, once the evidence it describes exists. The pause is implemented
as a section of its own, receiving and evaluating the summary, after round 2.

The returned work is reviewed with the live module rather than in a round of its own,
saving a review round: the round's review covers the double, the shared stages and the
live module together, and the returned work comes first in it because the live module
consumes the probe. Rejected: a round of its own before the live module, which would review
the stages the live module consumes while only the lane uses them, at the cost of a review
round; the same round in two sessions with the live module still to follow.

### D16 — The double mirrors the hosted account service's handling of a superseded token

`tools/account-lane-double` refuses a superseded refresh token `invalid_grant` at any
time. Presented within the configured grace, counting an instant exactly at its end as
within, the token is refused and nothing changes; presented past it, the token is refused
and the session's refresh token and writeback access tokens are revoked. No refresh is
accepted on a superseded token, so a token's supersession instant is set once, when a
refresh replaces it. The control ending an account's refresh tokens ends each live
session's current token and answers how many it ended; a superseded token is never live.
The fixture's grace stays a whole number of seconds of the double's time source, which the
lane's profile restates.

This mirrors the producer
([`lane-doubles.md`, "A double mirrors its producer"](../../../../docs/guidance/repository/lane-doubles.md#a-double-mirrors-its-producer)):
the hosted account service refuses a superseded token within its grace without revoking
and revokes past it. The contract (D3) obliges the refusal and the revocation past the
grace and leaves revoking within it to the service, so the shared probe checks what the
contract obliges, and the double mirrors the producer's choice beside it.

Rejected: accepting a superseded token within the grace, as the double first did, which is
more lenient than its producer and let a second lane refresh made with a superseded token
pass (implementation review 19 F1); refusing and revoking at any time, a grace of zero,
which is stricter than the producer and a deviation the double would have to state.

### D17 — The double's stated basis names its producer

The double's README, "Deviation from its producer", and `lane-doubles.md`, "A double
mirrors its producer", state that the account double mirrors the account service contract —
the identity specification's requirements and the vectors beside them — and, where the
contract leaves the account service a choice the hosted account service has made, such as
its handling of a superseded refresh token within its grace, that service's choice. They
name no private repository and not the hosted service's grace, which a run reads from the
topology. `marketplace-identity`'s statement that a double of the account service mirrors
the published contract stays true.

Rejected: leaving both saying the double mirrors the contract alone because no producer
exists, which the hosted service's existence makes false, and whose stated reason, that the
service is outside this repository, never distinguished it from the payments and mediation
doubles' producers.

### D18 — The harness package has an integration level

The `e2e-tests` package gains an integration level, a tests directory `integration/` beside
`unit/`, `smoke/` and `e2e/`, with a Make target run wherever the harness's unit target
runs: in `make test` and the Tests workflow's matrix that holds to it
([`test-targets.md`](../../../../docs/guidance/repository/test-targets.md)). The harness
browser's tests that start real loopback HTTP and TLS servers and drive `httpx` through
them move there, being integration under
[`test-levels.md`](../../../../docs/guidance/engineering/test-levels.md); its checks of pure
logic with no server stay unit tests. `test-placement.md`, "Test file layout", and
`TESTING.md`, "Four-Level Hierarchy", name the level (implementation review 19 F2).

Rejected: correcting the section's notes to state the tests' level while leaving them among
the unit tests, which keeps a unit lane that runs servers; a change of its own, which would
leave this change's tests misfiled at its closeout for a small, understood fix.

## Implementation record

Choices made and found during implementation, kept here as the tasks' notes were
compressed at closeout.

- **The refresh lock is not the store's lock** (D3). A refresh can write profile
  metadata while it holds the session lock, so the store-wide lock could not serve; the
  lock file is per profile, owner-only, and refuses a symlink and a directory others can
  write. A fresh compliance check during section 2 extended the lock to repeat writeback,
  logout and account deletion, and had a repeat login recheck bindings after its first
  writeback, where a concurrent sign-in can have created one.
- **The double refuses a superseded token before any other check** (D16), so a
  superseded token of a session a control already expired still revokes past the grace.
  Section 1's compliance check found the earlier form missing that revocation after
  expiry, and the controls' count needing to change; 4a's form counts each live session's
  one current token.
- **The double keeps its 0.2.0 version through 4a.** `make check-version-bumps` admits one
  step per change, and section 1 had already taken it; the buyer's 0.10.1 likewise
  carries 4b.
- **An unapproved code-grant login is a blocked skip, as the device grant's is** (D6,
  section 6). The plan gave the skip to the device grant, but the live requirement makes
  any login the topology does not approve within the run's bound a blocked skip. The
  module tells a code-grant login left without its callback apart by what the browser
  command printed into `market`'s error output: a 2xx page with no loopback redirect,
  awaiting a person, is unapproved; nothing printed fails naming the browser step
  (implementation review 39 F2); an error page or no answer fails naming reason and
  status. A refusal the service shows as a 2xx page cannot be told from a page awaiting a
  person, so it reads as unapproved, the skip naming the page's status.
- **The live module was rehearsed before the coordinator's run** (implementation review
  39 F1): against a standalone account double on wall time, its TLS root trusted through
  `SSL_CERT_FILE` alone, a grace of 3 seconds and a clock bound of 0, a watcher
  approving the device code and writing a kit-signed `listing.list` evidence file, every
  setting through `ARKHAI_ACCOUNT__` and `ARKHAI_LIVE__`. All nine stages passed and the
  five observations were logged made; without `SSL_CERT_FILE` the code grant failed and
  the rest were unproven; with no device approval the device grant was a blocked skip.
  No seam was added. The rehearsal found that a failed `market` login or logout was
  reported by its exit status alone; the stages now name `market`'s last error line, the
  issuer, its host and any other URL replaced by placeholders so no deployment is named.
- **Declined from section 6's compliance check:** injecting the proxy through
  `AccountServiceClient`'s `transport`, since the CLI's client offers no proxy parameter
  and the harness does not set its own process's proxy environment for one target; a
  shared factory for the live buyer's home, which has one use; moving `whole_seconds`
  into `live_verification.py`, which would make the shared stage module and the lane twin
  import the live helper (implementation review 39 F3, declined by the owner); and
  shortening the live marker's description below 100 characters, as no neighbouring
  marker's is.
- **The first live summary named account identifiers** (D13, section 7). It named the
  test account's subject and the account's and the development registry's principals, as
  D13 and task 7.1 then asked, against `repository-content.md`, "In a public repository";
  its build labels had the shape of commit prefixes. The public-content checker and the
  secret scan could catch none of it; the fresh-context check did. The owner chose
  relations in place of identifiers and approved the coordinator's force push of the
  sanitized summary. The replaced commit stays fetchable by id from the remote, which
  served it on 2026-12-06; it holds public keys and an account UUID, no credential. The
  owner accepted that exposure and requested no purge (pre-closeout review 61 F1). The
  change's records do not give the replaced commit's id.
- **The `market login` crash on a key another profile holds stays unowned** (pre-closeout
  review 61 F2): found on the development deployment during the live verification, it is
  a row of "Unowned work found by `add-buyer-account-login`" in the change index, on the
  owner's word.
- **Running the VM lane on one change's images.** `test-e2e-vm` with `IMAGE_SUFFIX`
  builds suffixed images but brings the stack up with the bare tags the lane's Compose
  files name, which another checkout may own; a Compose override naming the suffixed
  images and `test-buyer-machine` with `IMAGE_TAG` run the module on the change's images
  alone. Section 4c's lane runs were made so.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | `openspec/specs/test-compatibility/spec.md`, "The account login is verified live against a prepared topology" (by the archive's merge); `docs/development/TESTING.md`, "Live verification"; login's best-effort cache write in `openspec/specs/marketplace-identity/spec.md`, "Login writes the account key into an account-bound profile" (by the archive's merge) and `marketplace-identity/architecture.md`, "Account login and the account service"; the principle choosing the live verification form by default in `docs/guidance/engineering/system-tests.md`, "Locally verifiable and external-topology scenarios" |
| D2 | `docs/development/TESTING.md`, "Live verification" (any revision the deployment puts in the development environment, one across the run, labelled as its source revision, no release candidate); the one SCM revision as a topology requirement in `e2e-tests/README.md`, "Live verification"; the pause before pre-closeout has no permanent home, as the proposal records |
| D3 | `openspec/specs/marketplace-identity/spec.md`, "The account service rotates refresh tokens and the CLI keeps the newest" (by the archive's merge); `marketplace-identity/architecture.md`, "Account certificates"; the double's rotation in `docs/development/TESTING.md`, "Private Service Dependencies", and `tools/account-lane-double/README.md`; the lane's rotation stages, the reuse probe's revocation and the clock bound in `openspec/specs/test-compatibility/spec.md`, "The account login runs in the VM lane against the account double" and "A run uses one time source throughout" (by the archive's merge) |
| D4 | `e2e-tests/README.md`, "Live verification"; `test-compatibility/spec.md`, "The account login is verified live against a prepared topology" (by the archive's merge) |
| D5 | `e2e-tests/README.md`, "Live verification"; `test-compatibility/spec.md`, "The account login is verified live against a prepared topology" (by the archive's merge); the hosted web client signing through custody in `marketplace-identity/architecture.md`, "Account login and the account service" |
| D6 | `docs/development/TESTING.md`, "Private Service Dependencies"; `test-compatibility/spec.md`, "The account login runs in the VM lane against the account double" (by the archive's merge) |
| D7 | No permanent destination, as the proposal records: it observes nothing, and its reason is D1's principle |
| D8 | `test-compatibility/spec.md`, both account login requirements (by the archive's merge); `docs/development/TESTING.md`, "Live verification" and "Private Service Dependencies" |
| D9 | `e2e-tests/README.md`, "Live verification" |
| D10 | `docs/development/TESTING.md`, "Private Service Dependencies"; the stage module's docstring, `e2e-tests/tests/e2e/roles/helpers/account_login_stages.py` |
| D11 | `e2e-tests/README.md`, "Live verification"; the lane's settings in `docs/development/TESTING.md`, "Private Service Dependencies" |
| D12 | No permanent destination, as the proposal records: it places the other decisions' requirements |
| D13 | `docs/attachments/qualify-account-login-against-the-hosted-service/live-verification.md`, cited from `docs/development/ROADMAP.md`, "Goal 9" |
| D14 | `docs/development/ROADMAP.md`, "Goal 9", and the change index (roadmap and campaign index currency below) |
| D15 | No permanent destination, as the proposal records: it ordered this change's implementation |
| D16 | `tools/account-lane-double/README.md`, "What it serves" and "Controls and time"; `test-compatibility/spec.md`, "The account login runs in the VM lane against the account double" (by the archive's merge); `docs/development/TESTING.md`, "Private Service Dependencies" |
| D17 | `tools/account-lane-double/README.md`, "Deviation from its producer"; `docs/guidance/repository/lane-doubles.md`, "A double mirrors its producer"; `docs/development/TESTING.md`, "Private Service Dependencies" |
| D18 | `docs/guidance/repository/test-placement.md`, "Test file layout"; `docs/development/TESTING.md`, "Integration Tests" under "Four-Level Hierarchy"; the harness's test commands in `docs/development/VALIDATION_RUNBOOK.md` |
| Implementation record | The lock and the double's ordering, `marketplace-identity/architecture.md`, "Account certificates", and `tools/account-lane-double/README.md`; the browser-outcome classification, `e2e-tests/README.md`, "Live verification"; the login crash, the change index's unowned work; the rest, choices recorded here |
| Roadmap currency | `docs/development/ROADMAP.md`, "Goal 9": its current state gains rotation, the serialized refresh and the login's live qualification, citing the summary and `TESTING.md`; this change's open-gap row removed; "Done when" no longer names the qualification |
| Campaign index currency | `openspec/changes/README.md`: this change's row, `in closeout`, its Notes saying what it delivered and citing the summary, its link the archived directory; the campaign's dependency graph unchanged, since the change lands only at archive cleanup, which releases `add-buyer-compute-rfqs` |

## Open Questions

None. Whether the hosted web client should ever obtain account certificates, for writes a
route grants to accounts such as an RFQ posted from the web, is outside this change
(proposal, "Non-goals"); the MVP posts RFQs from the CLI.
