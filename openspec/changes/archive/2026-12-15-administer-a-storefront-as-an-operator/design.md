# Design

Settled with the owner on 2026-12-14. Decision numbers are the discussion's: D9, D10 and
D11 were added as the discussion raised them, and D8 is the implementation cadence.

## Context

A storefront's administrator routes already admit an operator's own key. The VM
storefront's admission core trusts every principal durably active under a configured
administrator subject (`market_storefront/admission.py`, `_Administrators`). Testing
against the 0.5.0 image found that a request signed by an operator key registered as an
administrator subject of its own, addressed to the storefront's principal, is admitted
through the public edge, and that its answer verifies.

What stands in the way is the client. Each compute storefront's CLI builds its
administrator client from the storefront's own signer:

- VM, `market_storefront.cli_common.admin_client`;
- bare metal, `arkhai_bare_metal_storefront.admin_cli._storefront_client`.

`resolve_storefront_signer` (`core_storefront/identity_config.py`) refuses any credential
but `[Identity.principal]`'s. The signer also becomes the client's `expected_publishers`,
and so the request's `Market-Audience`. `SyncStorefrontClient` already takes the signer and
the expected publishers separately. Only a seller-role client must be in its own publisher
set. So the fix is at the composition point.

Five more facts the design rests on:

- **The silent no-op is what the spec requires.** "Storefront authorization bindings are
  durable" (`storefront-publication/spec.md`) has configuration seed an uninitialized
  subject and afterwards only *cover* the durable active set. Two cases are legitimate:
  - a rotation's leftover principal;
  - a replacement named before its rotation is applied.

  A second person's key added to an existing subject passes the check too, and never
  activates. `initialize_administrator_identities` (administrators) and
  `seed_service_peers` (service peers) apply the same check.
- **Bare metal and API credits cap their administrators at two principals in all.** Each
  builds one `TrustedIdentitySet`, the rotation-overlap type, `max_length=2`
  (`market_identity/models.py`):
  - bare metal folds every `[Identity.administrators.<subject>]` subject's principals into it;
  - API credits has no subjects, and reads one flat list, `[identity.admin_principals]`,
    into it.
- **The services take their signing credential as a raw environment variable,
  `ARKHAI_IDENTITY_CREDENTIAL`.** `AGENTS.md` declares this as an exception to
  `configuration.md`'s secrets rule. The identity spec requires only that private signing
  material arrive through an approved secret boundary and be consumed only to build the
  signer ("Identity secrets never enter durable public carriers"). The registries already
  meet that with a mounted file their profile names.
- **The account certificate states no grant, and the role check sees only the principal.**
  Verifiers ignore claims they don't read; the contract's `unread_claim` vector carries
  `roles`. Role trust runs before certificate verification, and `Trust.allows` receives
  only the principal (`kit/authenticated-requests`).
- **Deployments use `strategy: Recreate`.** Every storefront chart and the provisioning
  chart deploy this way, so a startup refusal is an outage until the values are fixed.

Compatibility is measured against `marketplace-v0.5.0`, the latest release tag. The code
this change touches is unchanged since that tag.

## Goals / Non-Goals

**Goals:**

- Both compute storefronts' administrator commands run from an operator's own machine with
  the operator's own key, without the storefront's key leaving its Secret.
- Every storefront admits a list of administrators, keyed by subject.
- A configured principal that never activates is reported, not silent.
- Every signing service reads its credential from a file its configuration names.
- The operator handbook and the CLIs' own commands give the procedure.

**Non-goals:**

- Administrators by account or by role claim (`authorize-administrators-by-account`, then
  the roadmap's role and enterprise goal).
- Administrator operations for the seller's own acts: closing every listing, escrow claims
  and refunds, contact re-delivery (D5; an unowned gap).
- Deploying an operator's administrator entry, which is the deployment's work.
- Named targets in the operator's configuration (Open Questions).

## Decisions

### D1 — Both compute storefronts' CLIs, through one resolution

The VM and bare-metal administrator clients both resolve their signer and expected
publishers through one function in `core_storefront`. It sits beside
`resolve_storefront_signer`, which both domains already import, so no layer edge is added.
Each CLI passes its own loader's values: the storefront's principal, its
`credential_file` (D10) and the optional operator reference (D2, D3).

The interface has two operations:

- **The administrator signer.** It is the operator's credential when one is configured,
  else the storefront's own. Its expected publishers are always the storefront's configured
  principal.
- **The seller signer.** It is always the storefront's own. It refuses before anything is
  sent when an operator credential is configured, naming the command and that it runs in
  the storefront's pod (D5). The seller clients ask this operation rather than reading the
  configuration themselves.

`authorize-administrators-by-account` adds an account-certificate source to the same
resolution without changing its callers.

The API-credits storefront's CLI has no administrator client and is outside D1, though D9
and D10 reach it.

Rejected:
- **VM only**, as proposed. It leaves bare metal's identical restriction, and lets the two
  clients drift further.
- **VM now, bare metal as a gap row.** It is the same defect with the same fix, redone
  later.

### D2 — The operator's credential is a pointer, through the identity kit's providers

The operator's configuration holds a credential reference, a provider and a locator. The
secret is loaded from it only to build the signer, through
`market_identity.credentials.default_credential_registry()`:

- an owner-only, no-follow secret file (`secret_file.v1`);
- the OS keyring (`keyring.v1`);
- a named environment variable (`environment.v1`).

This is the client precedent: buyer credentials use exactly these providers. Errors name
the reference's fingerprint, never the secret.

Rejected:
- **A raw value in a new environment variable**, as proposed. It copies the services'
  environment-secret exception into a client, and has no owner-only check.
- **A key-file path only.** It is the same as the reference with the keyring dropped, and
  the sibling would widen it.
- **A buyer profile.** It would make an administrator identity a kind of buyer profile,
  which the local buyer profile boundary keeps separate.

### D3 — The CLI's existing configuration files name the storefront and the pointer

An operator's `$XDG_CONFIG_HOME/arkhai/storefront.toml` holds four things:

- `base_url`;
- `[Identity.principal]`, the storefront addressed, whose principal is the request's
  audience and the answers' expected publisher;
- a client-only `[Administrator.credential]` reference;
- beside it, `[Administrator] scheme`, the scheme the operator's key signs in (36 F1).

```toml
base_url = "https://vm.example.com:443"

[Identity.principal]
scheme     = "ed25519"
identifier = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"

[Administrator]
scheme = "ed25519"

[Administrator.credential]
provider = "secret_file.v1"
locator  = "/srv/operator/arkhai-prod/administrator.key"
```

A reference names where a key is, never what kind of key it is, and the storefronts admit
administrators in both identity schemes, `ed25519` and `eip191`. So the scheme is stated,
required beside the reference and refused without it, as the buyer CLI states it beside its
profile's reference (`market profile create --scheme`). The owner chose this in triaging
36 F1 over naming the operator's whole principal, which would also catch a wrong key on the
laptop at the cost of pasting a principal, and over narrowing operator keys to Ed25519,
which would strand an EIP-191 administrator key an operator already holds.

Administrator commands sign with `[Administrator.credential]` when it is present.
Otherwise they sign as the storefront from `Identity.credential_file`, so in-pod use is
one resolution with the laptop's. Each storefront's typed configuration declares the
section, so the server accepts and ignores it, and marks it client-only, so the charts'
generated values schema refuses it in a pod. `--storefront-url` still overrides the URL.

An operator of several storefronts keeps one configuration directory per storefront and
selects it with `XDG_CONFIG_HOME`, the one variable the loader consults. A URL and a
principal that disagree fail closed: either `421 audience_mismatch`, or an answer that
does not verify. The storefront's principal is pinned, never learned from its first
answer.

Rejected:
- **Flags on every command.** Three long values on about ten commands.
- **A named-target file.** A new format and loader. It is kept as an addition that does
  not change this file (Open Questions).

### D4 — A configured principal that is not durably active is warned about and reported

At startup the storefront logs one warning per configured principal that durable state
does not hold as active, naming its authority, subject and cause:

- `never_bound`: never bound to this subject. Either a second person's key on an existing
  subject, which configuration cannot add, or a replacement named before its rotation.
- `not_active`: bound, and since retired, disabled or past its overlap.

The signed administrator read `GET /api/v1/system/status` carries the same list:

```json
"identity": {
  "inactive_configured": [
    { "authority": "storefront.administrator", "subject": "operator",
      "principal": { "scheme": "ed25519", "identifier": "EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE" },
      "cause": "never_bound" }
  ]
}
```

This covers the VM storefront's administrators and service peers, and the bare-metal
storefront's service peers, which are durable subjects too. Bare-metal and API-credits
administrators are configuration alone, so a configured one is always active. The field is
additive.

The field travels typed (13 F3). Core's `HealthResponse`, which the VM and API-credits
status routes return, and bare metal's `BareMetalHealthResponse` each declare `identity`
with its `inactive_configured` list, since a route's model drops every key it does not
name. Both declare it required, so a conforming server never omits it or sends it null
(22 F3). Every storefront reports it: an empty list means it checked and found none. API
credits, with neither durable administrators nor service peers, always reports
`{"identity": {"inactive_configured": []}}`.

The existing refusals are unchanged: configuration that drops the durable primary or an
active overlap still fails startup. A deliberate removal of an administrator is the
deletion of its subject's entry, which ends its admission at once.

Rejected:
- **Document only.** The mistake stays silent.
- **Refuse `never_bound`.** Under `Recreate` it turns a mistake that grants nothing into an
  outage. It would also refuse an existing 0.5.0 deployment still carrying such a
  principal.
- **Refuse every inactive principal.** Every restart after an overlap expires would refuse.
- **Activate it from configuration.** It bypasses the two-proof rotation that "Storefront-owned
  principals rotate with bounded overlap" requires.

This follows `configuration.md`'s convention for a non-fatal state an operator must see: a
service says so at startup and on its status surface.

### D5 — The administrator never authenticates as a party; the seller's acts stay in-pod for now

"A storefront never authorizes its administrator as a party" is clarified and retitled,
with no change to what it admits. Its two halves agree:
- The storefront's seller is the storefront's own principal, established by the request's
  authentication and never by its body. A request signed under the `admin` role is refused
  on every party route.
- The administrator acts on the storefront's listings, negotiations and deals through
  administrator operations, which the storefront carries out as itself and records as the
  administrator's.

This is `adversarial-design.md`, "An administrator acts as its operator, never as another
party": the storefront's listings and claims are the operator's own resources.

The seller's acts that have no administrator operation stay in-pod:

| Command | Why it stays in-pod |
|---|---|
| VM `publish` close-all; bare metal `publish --abort-all` | seller routes |
| VM `escrow claim` and `escrow refund` | seller routes |
| VM `contact redeliver`; bare metal `redeliver-introduction` | they open the database |

In operator mode a seller command refuses before sending anything, through D1's seller
signer, naming the command and its in-pod form. The handbook lists these commands. The
administrator operations they lack are recorded as an unowned gap: closing a listing as
the operator under reconciliation, claiming and refunding a deal's settlement, and
re-delivery.

The owner reversed this decision's first framing, which held that an administrator
operation on a deal would contradict the requirement. It does not: the requirement already
permits it.

Rejected:
- **Build the administrator operations here.** That is a domain design of its own, around
  how an administrator close and a seller close meet reconciliation, and a second
  acceptance boundary.
- **Clarify without recording the gap.** The missing operations would be recorded nowhere.

### D6 — `administrator create-key` on both storefront CLIs

Both storefront CLIs gain `administrator create-key --reference <provider>:<locator>`,
from one module in `core_storefront`. It:
- generates an Ed25519 key through D2's provider, exclusively, for the two providers that
  can write one, `secret_file.v1` and `keyring.v1`;
- refuses `environment.v1` before generating anything, naming the provider as read-only
  (13 F5): a process cannot set its caller's environment. Administrator signing still
  loads all three providers, so an operator who keeps the key in a variable creates it in
  a file or the keyring, or brings their own;
- refuses an existing secret;
- prints the principal and the administrator entry to pin in a deployment's values, and
  nothing secret.

The operator runs the command from the installed CLI, as a buyer generates a key with
`market profile create --generate`; no Makefile target wraps it (38 O1). A required
`--reference` naming the target meets `operational-commands.md`'s "changes nothing when run
bare". The repository's other administrator keys are development values, committed under
`dev-env/identities/` or derived from the development mnemonic by `make
helm-topology-secrets`, and a deployment's own keys are supplied out of band; an operator's
key is generated by its holder outside any stack, so neither convention applies to it.

Rejected:
- **A script-only target.** It is usable only from a checkout.
- **`make administrator-key`, wrapping the command.** The owner dropped it in triaging
  38 O1: no other target generates a key, and it asks for a checkout and the storefront's
  environment that the installed CLI does not need.
- **`market profile create --generate`.** It ties the key to a buyer profile (D2).

### D7 — Where the settled behaviour is specified and documented

**Specifications:**
- `storefront-publication`:
  - D4's modified "Storefront authorization bindings are durable";
  - D9's modified "Storefront-owned principals rotate with bounded overlap", scoped to the
    durable subjects (22 F1);
  - D5's renamed and modified party requirement;
  - D9's list of administrators;
  - the operator-signed administrator commands (D1, D2, D3, D5, D6, D11).
- `marketplace-identity`: D10's credential file.
- `deployment-state`: D10's chart form, the credential a mounted file and the environment
  the configuration directory alone.

**Documents:** listed in `proposal.md`'s "Permanent documentation impact".

**Test levels, provisional for planning:**
- unit: the resolution and the credential reader;
- in-process integration:
  - an operator-signed command admitted when its key is pinned and refused when it is not;
  - a seller command refused in operator mode;
  - D4's warnings and status;
  - D9's three or more administrators on each storefront, a principal under two subjects
    refused, and API credits' retired `[identity.admin_principals]` refused;
  - on the VM storefront, two initialized subjects with different durable primaries naming
    one never-bound principal, refused naming both (22 F2);
  - a bare-metal administrator's key replaced through configuration, and a rotation
    naming a bare-metal administrator refused as not registered (22 F1);
  - `status` against a storefront that omits `identity` (D11);
- unit: the canonical client's `identity` parsing — absent, `null`, and wrong-kind values
  and entries (22 F3);
- chart render tests: the credential mount and its rendered path;
- the end-to-end lanes: every service on the file form.

### D8 — Implementation cadence

The change's implementation cadence is two rounds, each implemented in one session:

1. **The services' credential form (D10).** The kit's credential-file reader:
   - the three storefronts', provisioning's and the registry's composition roots on it;
   - the retired variable refused;
   - the storefront, bare-metal and provisioning charts mounting the Secret and rendering
     the path;
   - the compose stacks and `dev-env/identities`;
   - the lanes, the quickstarts, `DEPLOYMENT_AND_CONFIG.md`, marketplace identity's
     `configuration.md`, and `AGENTS.md`'s exception row.
2. **Everything else.**
   - The storefronts' administrator side: D9's list on bare metal and API credits, D4's
     warnings and status field, D5's clarified requirement.
   - The CLI: D1's resolution and its seller signer, D3's section, D11's `status`, D6's
     command and target.
   - The operator handbook, `storefront-publication/configuration.md`, and the gap row.

The services' form goes first because the in-pod CLI follows it.

The owner chose two rounds over the three recommended, which would have reviewed the
storefronts' administrator side apart from the CLI.

### D9 — Every storefront admits a list of administrator subjects

Every storefront (VM, bare metal, API credits) admits any number of administrator
subjects, each with one or two principals: one, or an old and a new during a rotation's
overlap.

- **VM** already does.
- **Bare metal** changes only its runtime fold. Its trust becomes the union of each
  subject's set, in place of one two-principal set across all subjects. Its configuration
  form is unchanged: a 0.5.0 configuration keeps its meaning, and one that 0.5.0 refused,
  naming three or more principals, becomes accepted, so no migration is owed.
- **API credits** has no subjects today: it reads one flat list,
  `[identity.admin_principals].identities`, into a two-principal set. It adopts bare
  metal's form, `[identity.administrators.<subject>]` with `principals`, and folds it as
  bare metal does (13 F1). The flat key is a renamed setting, so its first startup step
  refuses a configuration stating it in any layer, naming `[identity.administrators]`
  (`configuration.md`, "A setting that belongs to one domain is named for it"), and no
  alias maps it to a subject no operator chose. The compose profiles
  (`storefront.credits.toml`, `storefront.credits.lane.toml`) move to the new form, and
  the operator handbook's upgrade note names the key, beside D10's retired variable. A
  rollback fails closed: a 0.5.0 image given the new form finds no `admin_principals` and
  refuses at startup. The minor configuration bump D10 owes covers it.

```toml
# 0.5.0: refused after this change, naming [identity.administrators]
[identity.admin_principals]
identities = [{ scheme = "eip191", identifier = "0x90f79bf6eb2c4f870365e785982e1f101e93b906" }]

# after
[identity.administrators.storefront]
principals = [{ scheme = "eip191", identifier = "0x90f79bf6eb2c4f870365e785982e1f101e93b906" }]
```

Bare-metal and API-credits administrators stay configuration, never durable subjects, and
"Storefront authorization bindings are durable" is scoped to the VM storefront's
administrators and to service peers to say so (13 F2).

"Storefront-owned principals rotate with bounded overlap" is scoped the same way (22 F1).
Dual-proof durable rotation covers the VM storefront's administrators and the VM and
bare-metal storefronts' service peers. A bare-metal or API-credits administrator changes
principal by configuration: its subject names the old and the new principal while both are
to be admitted, and the old principal stops being admitted when a restart's configuration
no longer names it. Bare metal's identity routes refuse a rotation naming one of its
administrators as not registered, as they do today; API credits serves no identity routes.
No proof shows that the new key's holder agreed, which is the trust model bare metal has
today: whoever edits the configuration already controls who is an administrator.

Every storefront refuses at startup a principal named under two administrator subjects,
naming both subjects, before its trust is built (13 F4). A union of per-subject sets would
otherwise merge the duplicate silently, leaving two answers to which administrator acted.
Every storefront, the VM storefront included, checks the whole configured administrator map
before any durable seeding or coverage check (22 F2). VM's durable authority refuses a
duplicate only when it binds one, so two initialized subjects that each name one
never-bound principal would otherwise start, the principal reported `never_bound` twice.
Bare metal's flat set refuses a duplicate today only as principals not distinct "in all". A
0.5.0 VM configuration naming one principal under two subjects, with at most one of them
bound, started; after this change it is refused, naming both, and the operator handbook's
upgrade note says so. Under `Recreate` that is an outage until the values are fixed. It is
accepted, where D4 rejects refusing `never_bound` for the same reason, because a duplicate leaves the subject
ambiguous, and the subject is what this change and its sibling build on.

Administrators are keyed by subject because the subject is the unit the next two steps
attach to. Several email addresses become administrators along a three-step path:

1. a list of administrators, each a subject with its own key, in this change;
2. a subject matched by its account (`authorize-administrators-by-account`);
3. a grant to an account whose certificate carries a role an issuer is trusted to state
   (the roadmap's role and enterprise goal).

```toml
[Identity.administrators.alice]          # now
principals = [{ scheme = "ed25519", identifier = "EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE" }]

[Identity.administrators.carol]          # step 2, the sibling's (illustrative)
account = { issuer = "https://accounts.example.net", subject = "6f1c2a4e-0d7b-4c2e-9a53-1b8e7f0c9d21" }
```

Each later step adds a key beside `principals`, or a table of its own. Closed sections make
an older storefront refuse the new key rather than ignore a grant.

Rejected:
- **Bare metal only.** API credits would keep a cap that contradicts the owner's
  requirement that a storefront admit several administrators.
- **An explicit `role` per entry now.** It is a guess at RBAC that the enterprise goal
  would have to unpick.
- **Deferring.** Bare metal could not admit a second operator.

### D10 — Every signing service reads its credential from a file its configuration names

The three storefronts and the provisioning service read their signing credential from a
file their configuration names, `credential_file`. This is the registry's form: read once
to build the signer, and refused when it does not match the configured principal.

- **The charts.** They keep `identity.credentialSecret.{name,key}` unchanged, mount it
  read-only as a file, and render the path derived from the mount (`configuration.md`, "A
  private CA is mounted once, and each client names it", for the derivation).
- **The reader** lives in `kit/identity`, below provisioning and the storefronts alike, and
  the registry adopts it, so the repository has one form.
- **The retired variable.** `ARKHAI_IDENTITY_CREDENTIAL` is refused at startup, naming
  `credential_file` (`configuration.md`, "A setting that belongs to one domain is named for
  it").
- **The in-pod CLI** signs from the same `Identity.credential_file`.
- **`AGENTS.md`'s exception row shrinks** to this form: every signing service reads its
  credential from a file its configuration names, never as a setting.

The services read a plain path, not the kit's strict `secret_file.v1` provider. That
provider requires the file to be owned by the process's user with mode `0600`, and a
Kubernetes Secret volume is root-owned. The operator's laptop keeps the strict provider
(D2).

The owner's rule decided the scope: the raw variable could stay only if it let users keep
their 0.5.0 CLIs. It does not. No 0.5.0 CLI can administer as an operator, so the CLIs
change anyway, and the configuration is brought into line with the guidance in this
change. The services' own move strands no 0.5.0 CLI: a storefront never sees how its
client got its key. This is specific to this change, coming right after 0.5.0, and to
avoiding a further release now; it is not a general rule.

Compatibility against `marketplace-v0.5.0`: deployment values unchanged, no wire or
persistence change, and each service's configuration takes a minor bump before 1.0.0
(`package-versions.md`, "Before 1.0.0"). The operator handbook's upgrade note names the
retired variable for a seller who runs a storefront by hand.

This answers `check-storefront-environment-reads`' "Signing material" question; that
change's design reverifies against what lands.

The owner reversed the recommendation to leave this to an unowned gap row.

Rejected:
- **Storefronts only.** It leaves a one-service exception.
- **A change of its own.** It splits one release's work for no gain on the wire.

### D11 — `status` on both storefront CLIs

`market-storefront status` and `bare-metal-storefront status` sign through the
administrator client and print the signed system status, every field the storefront sent,
D4's `identity.inactive_configured` among it. The canonical client's `HealthResponse`
gives its wire form back (`to_dict`), so the diagnostics it types and the domain fields it
keeps in `extra` are printed alike (36 F2). This is the handbook's verification step after an
operator's key is pinned, and the only way D4's report reaches an operator. Its precedent
is the other administrator commands over the same client.

The canonical client's `HealthResponse` gains a typed `identity` field, read by both CLIs'
renderers, rather than leaving the key in `extra` (13 F3). A storefront built before this
change omits it; the client reads that as `None`, and `status` prints that the storefront
does not report inactive principals. `None` is not an empty list, which means the
storefront checked and found none: reading an older server's silence as clean would
reassure an operator diagnosing a `403`.

The client reads `None` only when the key is absent (22 F3). A present `identity` must be
an object whose `inactive_configured` is a list, each entry naming an authority, a subject,
a principal, and a cause of `never_bound` or `not_active`. Anything else, `null` included,
is refused as a malformed status, and `status` exits with an error naming the field. No
conforming server sends one (D4 declares the field required), so a malformed value means a
broken or foreign server, and printing the older-server message for it would hide the
report an operator came for.

Rejected:
- **Nothing.** D4's report would be reachable only by a hand-signed request.
- **A malformed `identity` rendered as an invalid report.** It keeps the rest of the
  status readable, but adds a third presentation state, in two CLIs, for a value no
  conforming server sends.

## Risks / Trade-offs

- **[A Secret mounted as a file is readable by anything in the pod that runs as the
  service's user]** → The same is true of the environment today, and the file is not
  inherited by subprocesses nor visible in `/proc/<pid>/environ`.
- **[An operator key on a laptop is a new place an administrator credential lives]** → It
  is one key per person, pinned under its own subject, removable by deleting that subject.
  It replaces the alternative of copying the storefront's key out of its Secret.
- **[A warning can be missed]** → The same list is on the signed status read and its
  `status` command, where an operator looks after a `403`.
- **[Two credential shapes: a plain path for services, a provider reference for the
  operator]** → Each fits where it runs. The strict provider would refuse a Secret volume.

## Migration Plan

Deployments upgrade with unchanged values: the charts mount the existing Secret as a file
and render its path. A storefront or provisioning service run by hand moves its key from
`ARKHAI_IDENTITY_CREDENTIAL` into a file and names it in `credential_file`. Startup refuses
the variable, naming the setting. An API-credits storefront moves its
`[identity.admin_principals]` list to `[identity.administrators.<subject>]`, one subject per
administrator; startup refuses the old key, naming the new (D9). A VM configuration naming
one principal under two administrator subjects, which 0.5.0 started when at most one of
them was bound, is refused naming both; the principal stays under the subject it belongs
to (D9). Operators install the new CLI, run `administrator create-key`, and have their principal pinned under a subject of their own. A
deployment whose values carry a principal under an existing subject sees it reported as
`never_bound`. Removing it, and pinning it under its own subject, makes it an
administrator.

## Open Questions

- **Named targets in the operator's configuration** (D3's rejected alternative). Revisit
  when one operator routinely administers more than two storefronts, or when the sibling's
  account sources make a per-target choice of credential common.

## Implementation notes

What implementation settled within the decisions above, kept here as the task notes are
compressed:

- **The status read's model is not the liveness probe's (D4).** `identity` is required
  on `SystemStatusResponse`, which extends core's `HealthResponse`, and on bare metal's
  `BareMetalSystemStatusResponse`, not on the models the unauthenticated probes return
  (`/health`, `/api/v1/system/health`). Required there, a probe would either disclose
  configured administrator principals or send an empty list it never checked.
- **The VM status route also admits a site's service peer**, which therefore reads
  `identity`, configured administrator public principals among it, as it reads the rest
  of the VM status. The field is required, so withholding it would mean an empty report
  the storefront did not check. The administrators' report reads SQLite on the event
  loop, as their admission already does on every request.
- **The administrator map is checked inside `initialize_administrator_identities` (D9),**
  as its first step, rather than as a call beside it in `server.py`, so every caller
  checks the whole map before any subject is seeded.
- **A seller command that does other work before it signs refuses first (D5).** VM
  `settlement contact redeliver` opens the database before it signs, so
  `core_storefront`'s `refuse_seller_command` is split from `seller_signer`, and the
  command refuses operator mode before its address-book check and its database. The
  refusals name each command's full form (`market-storefront publish --abort-all`, the
  VM close-all).
- **Both CLIs print through one module (D11),** `core_storefront.administrator_output`,
  which reads the status through a `SystemStatus` protocol, since `core/storefront`
  takes the canonical client as a development dependency alone; its unit test fits the
  client's model to the protocol from the client's contract fixture
  (`storefront_client.fixtures.system_status`), which also holds the producer's and the
  client's cause vocabularies to one set.
- **The 421 case (D3).** Against a storefront other than the one pinned, the reached
  storefront answers `421`, signed by itself, which the CLI refuses as `wrong_principal`;
  `audience_mismatch` is the storefront's code to send, and no CLI test reads it.
- **Credential files under Compose (D10).** Each stack mounts a key file named for the
  role it binds, so a storefront and a registry never share a file even where the
  development keys coincide. `compose/seller.yml` moved to the file form too, and its
  provisioning principals, set under keys the service never read, became the
  `PROVISIONING_*__{SCHEME,IDENTIFIER}` settings it reads, each identifier quoted since
  the loader reads a variable as TOML.
- **What D10 does not reach.** The API-credit authority reads its `site_signing_key_file`
  its own way, and the gated credits middleware still accepts `IDENTITY_CREDENTIAL`;
  neither is a storefront, provisioning service or registry. The registry never read
  `ARKHAI_IDENTITY_CREDENTIAL`, so only the storefronts and provisioning refuse it.
- **One bump cascade (D10).** Bumping `kit/identity` moved every exact pin on it, which
  changes each pinning project's wheel at a version `marketplace-v0.5.0` recorded, so
  every project in the closure of exact pins from `kit/identity` took one bump: minor
  where the change alters its interface or configuration, patch elsewhere.
- **What was not run.** The lanes were not brought up whole locally, since their fixed
  project names and host ports collide with another change's lane on the same host;
  each signing service was started alone from its mounted file instead, and the
  pipeline's lanes are the deal evidence. The handbook's `kubectl exec` form and its
  `XDG_CONFIG_HOME` selection were not run; the CLI commands it gives are the ones the
  application integration tests run against the real app over HTTP. Starting the
  services, the API-credit lane's images were found unsuffixed, recorded as unowned
  work in the change index.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 | `openspec/specs/storefront-publication/spec.md`, "A compute storefront's administrator commands sign with an operator's credential", by the archive's merge; `openspec/specs/storefront-publication/configuration.md#administering-from-an-operators-machine`, which takes the bare-metal CLI paragraph's signing for both CLIs; `openspec/specs/storefront-publication/architecture.md#role-and-service-peer-identity`, the signer resolved apart from the principal addressed |
| D2 | `openspec/specs/storefront-publication/configuration.md#administering-from-an-operators-machine`; `docs/operator-handbook.md#administering-a-storefront-from-an-operators-machine`, steps 1 and 3 |
| D3 | `openspec/specs/storefront-publication/configuration.md#administering-from-an-operators-machine`; `docs/operator-handbook.md#administering-a-storefront-from-an-operators-machine`, step 3, with one configuration directory per storefront |
| D4 | `openspec/specs/storefront-publication/spec.md`, "Storefront authorization bindings are durable", by the archive's merge; `openspec/specs/storefront-publication/configuration.md#system-status`; `openspec/specs/storefront-publication/architecture.md#role-and-service-peer-identity`, why a configured inactive principal is reported rather than refused; `docs/operator-handbook.md#administering-a-storefront-from-an-operators-machine`, step 4, and `docs/operator-handbook.md#upgrading-from-marketplace-050` |
| D5 | `openspec/specs/storefront-publication/spec.md`, "A storefront's administrator never authenticates as a party and acts through its own operations", renamed and modified by the archive's merge; `openspec/specs/storefront-publication/architecture.md#role-and-service-peer-identity`; the in-pod commands in `docs/operator-handbook.md#administering-a-storefront-from-an-operators-machine` and `openspec/specs/storefront-publication/configuration.md#administering-from-an-operators-machine`; the missing administrator operations as an unowned row of `openspec/changes/README.md`, "Lesser goal — Service-to-service trust and event delivery" |
| D6 | `docs/operator-handbook.md#administering-a-storefront-from-an-operators-machine`, step 1; `openspec/specs/storefront-publication/configuration.md#administering-from-an-operators-machine`; the spec requirement of D1 |
| D7 | No permanent destination: it places the other decisions |
| D8 | No permanent destination: the cadence is the change's own |
| D9 | `openspec/specs/storefront-publication/spec.md`, "Every storefront admits a list of administrator subjects" and the modified "Storefront-owned principals rotate with bounded overlap", by the archive's merge; `openspec/specs/storefront-publication/configuration.md#administrator-subjects`; `openspec/specs/storefront-publication/architecture.md#role-and-service-peer-identity`, its durable-subject and rotation sentences scoped to the VM storefront's administrators and the service peers, and the configuration-only administrators beside them; `docs/operator-handbook.md#upgrading-from-marketplace-050`, the retired `[identity.admin_principals]` and the refused duplicate; the three-step path in `docs/development/ROADMAP.md#goal-9--let-buyers-request-compute-and-be-introduced-to-sellers-who-can-supply-it` |
| D10 | `openspec/specs/marketplace-identity/spec.md`, "A signing service reads its credential from a file its configuration names", and `openspec/specs/deployment-state/spec.md`, "Independently deployable bare-metal seller role" and "A storefront's configuration reaches it through its configuration system", by the archive's merge; `openspec/specs/marketplace-identity/configuration.md#the-signing-credential-file`; `AGENTS.md#exceptions-to-shared-guidance`, its row for the secrets rule; `docs/guidance/repository/service-configuration.md`; `docs/guidance/repository/chart-render-tests.md`; `docs/development/DEPLOYMENT_AND_CONFIG.md#kubernetes-configmap-and-secret-mounting`, `#per-domain-stack-composition` and `#bare-metal-role-configuration`; `docs/seller-quickstart.md#prerequisites` and `#5-bring-it-up`; `docs/bare-metal-seller-quickstart.md#prepare-service-credentials`; `dev-env/identities/README.md`; `docs/operator-handbook.md#upgrading-from-marketplace-050` |
| D11 | `openspec/specs/storefront-publication/spec.md`, the requirement of D1, by the archive's merge; `openspec/specs/storefront-publication/configuration.md#administering-from-an-operators-machine`; `docs/operator-handbook.md#administering-a-storefront-from-an-operators-machine`, step 4 |
| Implementation notes | The status model apart from the probes: `openspec/specs/storefront-publication/configuration.md#system-status` (`/health` never carries the list); the credential-file form under Compose: `dev-env/identities/README.md`; the unsuffixed API-credit images: `openspec/changes/README.md`, "Unowned work left by this campaign" of "Unblocking work — the local end-to-end stack"; the rest is this change's own |
| Specification text behind the code | `openspec/specs/storefront-publication/spec.md`, "Every storefront admits a list of administrator subjects" (the API-credits section's spelling and its refusal of no subject) and "Storefront authorization bindings are durable" (never on the liveness probes); `openspec/specs/marketplace-identity/spec.md`, "A signing service reads its credential from a file its configuration names", its chart scenario; fixed after the archive's merge |
| Roadmap currency | `docs/development/ROADMAP.md#goal-9--let-buyers-request-compute-and-be-introduced-to-sellers-who-can-supply-it`: its row "Sellers and their administrators authenticated by account" gains D9's three steps, the first, administrator subjects, holding today, the second `authorize-administrators-by-account`'s, the third the role and enterprise goal's |
| Campaign index currency | `openspec/changes/README.md`, "Lesser goal — Service-to-service trust and event delivery": this change's row `in closeout`, linked to its archived directory; its graph line naming what it delivers; the D5 gap row naming the in-pod commands as they landed; `check-storefront-environment-reads`' Notes, that its "Signing material" question is answered and its design reverifies; a row in "Unblocking work — the local end-to-end stack" for the unsuffixed API-credit images |
