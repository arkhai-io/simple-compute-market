# Design: connect-compute-storefront-cli

## Context

A self-hosted compute seller obtains a registry write key only from staff, through a
registry's shared-secret administrator route, and nothing issues a Payments or Mediation
key to a storefront; the seller quickstarts list both keys and have the seller paste them
into `storefront.secrets.toml`. The marketplace's Webapp is adding a storefront
connection service: a flow in the shape of the device authorization grant, started by the
storefront, approved by the seller in the signed-in web app, and redeemed once by the
original client, which receives a dedicated registry write key per requested registry and,
for a paid connection, one Payments and Mediation key. This change is SCM's side of that
flow, for the VM and bare-metal storefronts.

Facts the design rests on, read on this branch:

- **Two seller CLIs, no connect command.** `market-storefront` (VM,
  `domains/vms/storefront/src/market_storefront/cli.py`) and `bare-metal-storefront`
  (`domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/cli.py`) share their
  logic through `core/storefront` (`core_storefront.administrator_key` is the precedent)
  and register thin commands. An administrator command, `publish` among them, signs
  through the administrator client: as `[Administrator.credential]` where the configuration
  names one, otherwise as the storefront where it is one of `[Identity.administrators]`
  (`core_storefront.administrator_signing`). Only a seller command, `publish --abort-all`,
  signs as the storefront alone, from `[Identity] credential_file`, and so runs in the
  storefront's pod (`arkhai_bare_metal_storefront/admin_cli.py`).
- **Where the deployments keep the storefront's files.** On the bare-metal Compose stack the
  storefront's credential and its secret overlay are the operator's own files on the host,
  under `/run/operator/` in the bare-metal quickstart, mounted read-only into the container.
  The VM Compose stack, `compose/seller.yml`, mounts the public configuration and the
  credential (`SELLER_IDENTITY_CREDENTIAL_FILE`) read-only, and no secret overlay at all,
  though the VM quickstart tells the seller to supply secrets through one. The chart renders
  its public configuration as `storefront.json` into a ConfigMap and mounts the overlay and
  the credential from Secrets, all read-only. A path-valued setting, such as a
  `ca_bundle_path`, names a path inside the container.
- **The storefronts' loaders read fixed files.** Both storefronts build their settings over
  `storefront.toml`, `storefront.json` and `storefront.secrets.toml` under the XDG
  configuration directory, then the environment (`market_config.config_loader`, the bare-metal
  storefront's `settings_source`); `set_user_config_path` replaces the first file only, and
  nothing takes an overlay path or an overlay held in memory.
- **Where the storefront reads its keys.** A registry write key is `[registry.auth]."<url>"`,
  the Payments key `[Settlement.arkhai_payments].api_key`, and the Mediation key the
  `api_key` of a `[[DisputeCredential]]`, bound to an authority's `(interface, origin,
  account, record_key)` (`kit/deal-lifecycle/src/market_deal_lifecycle/configuration.py`).
  All three belong only in the Secret overlay `storefront.secrets.toml`
  (`settlement-configuration`, "Uniform configuration precedence and secret placement"),
  which the documented Compose overlay mounts read-only and the chart mounts from a
  Kubernetes Secret. The storefront reads its settings once, at startup.
- **Writing configuration.** `market_config`'s atomic write with backup, with `tomlkit`,
  keeps comments and unrelated values, writes an exact private backup at 0600, refuses a
  stale original, and refuses a second replacement while its backup exists; its backup is
  always `<file>.bak`, created exclusively, with no other name and no way to skip it
  (`kit/config/src/market_config/settlement_migration.py`). The settlement migration's
  "Explicit atomic configuration migration" uses it for a one-time change, not a recurring
  lifecycle.
- **The storefront's status is an administrator's.** `GET /api/v1/system/status` admits the
  `admin` and `service` roles only, in both storefronts; the storefront's own principal is
  admitted as `seller`.
- **Credentials have two forms and several layers.** `[Settlement.arkhai_payments]` and a
  `[[DisputeCredential]]` each take `api_key` or `api_key_env`, never both; two
  `[[DisputeCredential]]` bindings for one authority are refused, and the Mediation access
  check reports them as a failed configuration, reading the authority with neither. Both storefronts' loaders
  concatenate a list stated in two configuration layers; `market_config.resolution`'s
  replacement of a list is not what they load through.
- **A negotiation refuses through two exceptions.** The acceptance hook refuses by raising
  `OfferUnfulfillableError`, answered 409 `offer_unfulfillable`, or
  `NegotiationUnavailableError`, answered 503 `listing_source_unavailable`
  (`market_negotiation_runtime.runtime`, the storefronts' negotiate controllers).
- **No read-only write-key check.** `POST /api/v1/listings/validate-publish` takes read
  access; every route a write key grants writes something
  (`core/registry/src/core_registry/api/`).
- **Payout readiness gates publication per mechanism.** An unready mechanism's options are
  not published while ready peers publish (`storefront-publication`, "Publication derives
  all ready settlement options"; `settlement-configuration`, "Readiness blockers state
  their kind").
- **External producers are consumed through vendored contracts.** Payments and Mediation
  ship a schema and test vectors SCM vendors under `contract_data/`
  (`kit/arkhai-payments`, `kit/arkhai-mediation`), and signed protocol messages in tests
  come from the producer's fixture (`contract-fixtures.md`).
- **No configured anchor for the connection service.** SCM reads no registry directory and
  no seller-services document. The buyer's account service is reached through a configured
  `[Account] issuer`, never one taken from a registry (`core/buyer/src/core_buyer/account_login.py`).

The provider's contract, as SCM consumes it:

| Route | Signed by | Client-key proof | Exact retry |
|---|---|---|---|
| `POST /v1/storefront-connections` (start) | storefront principal | no | refused |
| `POST /v1/storefront-connections/token` (poll and redeem) | storefront principal | yes | sealed original within 10 minutes |
| `POST /v1/storefront-connections/{c}/installation` (acknowledge) | storefront principal | yes | recorded outcome |
| `PUT /v1/storefront-connections/{c}/checks` | storefront principal | no | recorded outcome |
| `POST /v1/storefront-connections/{c}/payout-status` | storefront principal | no | read again |
| `DELETE /v1/storefront-connections/{c}` (disconnect) | storefront principal | no | recorded outcome |

Every request is signed under the version 3 profile as `Market-Role: seller` with the
connection service's principal as its audience; every answer is signed under the version 3
response profile and says nothing after its `validUntil`. The client key is a fresh Ed25519
key per connection, vouched for in the signed start, whose proof travels in
`Storefront-Client-Proof` over `arkhai.storefront-client-proof.v1`, the operation, the
request id and the body digest. An acknowledgement states each issued credential
`installed` or `verified`: an `installed` one must arrive within 10 minutes of issue or the
connection's keys are revoked; a later all-`verified` one moves the connection to
`verified` and, for a replacement, retires the connection it replaces. A payout status
answer carries its own `valid_until`; how long a `ready` one is valid is the provider's, read
from its published fixture (D4), and nothing here assumes a minimum (D6). Discovery is a
signed `arkhai.seller-services.v1` document at `/.well-known/arkhai/seller-services.json`
on the web app, signed with the registry directory's authority key, whose
`storefront-connection` entry names the environment, the service origin, the verification
URI and the service principals. A start names at least one registry, by its authority name,
and is refused for any registry the service does not issue for; registry issuance there
waits on this repository's `recover-registry-key-issuance`.

The marketplace's last release, `marketplace-v0.5.0`, carries no connection, so everything
here is new against it.

## Goals / Non-Goals

Goals: from either seller CLI, connect a storefront through the signed-in approval,
install exactly the issued credentials into the storefront's protected secret overlay,
verify them, and acknowledge; check readiness without writing, and report it as the
storefront's claim; replace and disconnect a
connection; hold paid publication on payout readiness for a connected paid storefront; and
keep manual setup and every manually owned value working.

Non-goals:

- The connection service, its approval page and its issuers, which are the Webapp's.
- Registry key issuance, which is `recover-registry-key-issuance`'s, and binding a write key
  to its signer, which is `bind-registry-write-keys-to-principals`'s.
- Approving an offer before its first publication, which is
  `retain-compute-publication-approval`'s (D13), and consuming the Payments fee quote in SCM,
  which is `consume-payments-fee-quotes-in-scm`'s. Each is held on its own branch and is not
  yet on this change's base.
- Writing a Kubernetes Secret from the CLI.
- Any staff gate, and any live credential, account, provider or registry operation while
  proving the change.

## Decisions

### D1 — The CLI installs into the storefront's existing protected secret overlay

`connect --secrets-file <path>` merges into the operator's own `storefront.secrets.toml`
only the values the connection owns, and leaves every other value and comment as it was:

```toml
[registry.auth]
"https://registry.arkhai.io" = "rk_…"        # installed by connection sc_01JF8Q2W7K…

[Settlement.arkhai_payments]
api_key = "sk_…"                             # installed by connection sc_01JF8Q2W7K…

[[DisputeCredential]]
interface  = "<the configured [[Dispute]] authority's interface>"
origin     = "<the signed Mediation origin (D5)>"
account    = "<its account>"
record_key = "<its record key>"
api_key    = "sk_…"                          # installed by connection sc_01JF8Q2W7K…

[StorefrontConnection.installed]
connection = "sc_01JF8Q2W7K…"                # public; the running storefront reports it (D2)
case       = "paid"                          # public; `paid` or `introductions` (D6)
owns = [                                     # public; the values this connection installed
  { setting = 'registry.auth."https://registry.arkhai.io"', sha256 = "9c1f…" },
  { setting = "Settlement.arkhai_payments.api_key",         sha256 = "4be0…" },
  { setting = "DisputeCredential[<interface>, <origin>, <account>, <record_key>].api_key", sha256 = "e27a…" },
]
```

The installed marker holds the connection id, its case, and the connection's ownership
mark, none of them a secret; the service's origin and principals are never copied into it,
so a rotation at the service leaves nothing stale here (D6). **The ownership mark** is
`owns`: each setting the connection installed, by its path, with the SHA-256 of the value
installed there, which reveals nothing of a random key. A value is the connection's only
while its setting is listed and its digest still matches; one the seller has since changed
is the seller's (D12). A registry's URL is matched as the storefront matches it when it looks
its write key up, so a spelling differing only in the case of the scheme or host, or in a
trailing slash, names the same setting. The trailing comments are a courtesy to the reader, and nothing reads
them.

**Where the CLI runs.** The CLI works on the operator's own protected source files, never
inside the running container, whose mounts are read-only. `connect`, `connect verify`,
`check` and `disconnect` take the storefront's public configuration (`--config`), its secret
overlay (`--secrets-file`) and its credential (the configuration's `[Identity]
credential_file`, or `--credential-file`) as explicit paths:

- **Compose, VM and bare metal alike:** the host files the stack mounts read-only, through a
  documented one-off `docker compose run --rm` of the storefront's service that mounts the
  overlay writable. Nothing is copied: they are the files the deployment reads. The VM
  stack, `compose/seller.yml`, gains the secret overlay's read-only mount for its storefront,
  from a copy of a committed `storefront.secrets.toml.example` in `seller-secrets/`, a
  gitignored directory private to the seller, owned by the image's user (uid 1000) at 0700
  and holding only the overlay and what is kept beside it. The running service mounts the
  overlay file alone, read-only; the one-off run mounts the directory writable, so the
  atomic replacement, the backup, the state record and the key files stay on the host, and
  a restart loads the replaced overlay, as `configuration.md`, "A stack's configuration lives in committed files",
  gives a stack a person runs; the `.example` names every field and holds no secret. The
  mount names a variable that must be set, as the credential's does, and a missing file
  fails the stack's start clearly, naming it, never mounting the empty directory Docker
  would create at a missing source; how it fails is planning's to settle. That file is the
  VM Compose seller's `--secrets-file`.
- **The chart:** the local files the seller built the storefront's Secrets from, and, as
  `--config`, the release's rendered `storefront.json`, exported from its ConfigMap or
  rendered by `helm template` from the release's values. A seller who no longer holds the
  Secrets' files exports their current overlay and credential first, and loads the written
  overlay back into its Secret, a documented step; the export is the cost of having no
  Secret writer (Open Questions). The documented run is a one-off `docker run` of the
  release's storefront image with those files mounted at the chart's paths.

In each documented run, every path the configuration names resolves as it does for the
storefront. A CLI installed on the host remains possible where the configuration's paths are
host paths.

The client key, the device code and the state record are kept beside the overlay (D8).
Before it starts a connection, the CLI refuses, naming each, a public configuration it
cannot read, an overlay, or a directory beside it, it cannot write, a directory beside the
overlay that another user owns or that its group or others can write, a public
configuration and an overlay that are one file, and any path-valued
setting the run reads — a `ca_bundle_path` among them — that does not name a readable file
where the CLI runs, so no approval is asked for what cannot be installed or checked. It
refuses to overwrite a value it did not install (D12). It writes
through `market_config`'s atomic replacement with `tomlkit`, at 0600, which this change
gives a caller-chosen backup path and a mode with no backup, the migration's own calls
keeping `<file>.bak` as their default:

- **First install.** A missing overlay is created exclusively, at 0600, with no backup.
- **A backup per operation.** Each install, replacement or disconnect writes its own exact
  backup, `<overlay>.<connection>.bak`, at 0600, through the atomic replacement's
  caller-chosen backup path, and removes it only when that operation ends: verified, rolled
  back, or disconnected. A backup left by another connection's operation refuses a new one
  and is named, so two operations never overlap. A backup is written whole or not at all:
  staged beside the overlay and linked into place.
- **Recovery.** Each operation has a write-ahead state record (D8); `connect --resume`
  continues it. An operation that lapsed past the provider's window before its `installed`
  acknowledgement was sent, a check that fails before that acknowledgement, and a
  definitive verification failure after it (D10) roll the overlay back; an unknown outcome
  rolls nothing back (D8).
- **A rollback restores only an unchanged overlay.** The state record keeps the SHA-256 of
  the exact bytes the operation wrote, and whether it created the file. Before any rollback
  the CLI compares the overlay with that digest. When it matches, the CLI restores the
  backup through the atomic replacement in its mode with no backup, whose stale-original
  checks cover a change between the comparison and the write, so a restore leaves no other
  backup behind; or it removes the file it created. When it differs —
  the seller has edited the overlay since — the CLI rolls nothing back: it keeps the backup,
  reports a conflict naming the overlay, the backup and the connection's marked values,
  exits non-zero, and leaves the operation in its phase, so the seller resolves it by hand
  and runs the command again. The conflict names what resolves it: the created file
  deleted, or the original bytes put back.
- **A backup is used or discarded only as the original.** Before restoring from a backup or
  removing it, the CLI checks its bytes against the record's digest of the original file. A
  backup holding anything else was changed after the CLI wrote it: whether the overlay holds
  the written bytes or the original ones, the CLI restores nothing from it, neither renames
  nor deletes it, and reports a conflict asking the seller to move it out of the overlay's
  directory without printing its contents. Until then the operation stays open, so no new
  one starts.
- **A rollback run again ends where the write is already undone.** A created overlay that
  is absent is removed. An existing overlay holding its original bytes, its backup holding
  them too or gone, is restored: the state record keeps the original file's SHA-256 beside
  the written one, so a rollback stopped after its restore, or a seller who put the bytes
  back, is recognised.
- **A created overlay is removed through a guarded removal.** A new `market_config`
  operation beside the atomic replacement renames the file to a private name in the same
  directory, compares the renamed bytes with the written digest, and deletes them only when
  they match. When they differ, it links the file back to the overlay's path without
  replacing anything there, keeps the private copy when a new file has taken the path, and
  reports the conflict as above. An edit either lands in the renamed file, where the
  comparison finds it, or makes a new file at the path, which the removal never touches. A
  removal stopped after its rename leaves the file in its private holding directory, so a
  rollback of a created overlay looks there first, whether or not a file is at the path, and
  judges what it finds as the removal would: the written bytes deleted, an edit linked back
  without replacing anything, and nothing touched where what is there cannot be judged. An
  edit that cannot go back because another file has taken the path is a conflict naming the
  held copy, never a success that leaves it unnoticed.

The recurring lifecycle is built on the helper's atomic replacement and staleness check,
parameterized as above, and on the guarded removal; it does not reuse the migration's
one-time backup lifecycle. The install writes the operation's backup; a restore writes
none; the operation's end — verified, rolled back, or disconnected — removes it.

The running storefront uses the new values after its next restart.

Rejected:

- **A CLI-owned overlay layer**, `storefront.connection.secrets.toml`: it adds a precedence
  layer to both storefronts' loaders and a Secret key to the chart, and a manual and a
  connection key for one registry then conflict by precedence.
- **Credential references** (`keyring.v1:`, `secret_file.v1:`) for each key: they change
  three settings' schemas across settlement configuration and registry authorization, and
  no chart holds a keyring.
- **Hot installation through the storefront's admin API**: it would keep secrets in the
  storefront's database, which "Uniform configuration precedence and secret placement"
  forbids.
- **Writing the Kubernetes Secret** from the CLI: it needs cluster credentials; deferred.
- **Running the CLI in the pod**, reading the mounted overlay and writing the merged overlay,
  backup, client key and state to a writable directory the seller then loads: the atomic
  replacement, its staleness checks and the guarded rollback would then guard a copy, not the
  file the storefront reads, and a rollback becomes a second load by hand.
- **A storefront route that signs the connection's requests as the storefront**, so the CLI
  runs wherever an administrator credential lives: a new signing interface on the storefront,
  with its own admission and abuse surface, for a step a seller runs rarely.
- **A path map, `--root`, translating the container's paths to the host's**, so a CLI on the
  host reads every path-valued setting: a second, hand-written copy of the deployment's
  mounts, which drifts from the stack, and a wrong prefix fails as silently as the gap it
  closes.
- **Leaving the VM Compose stack without an overlay and documenting a mount the seller
  adds**: the documented VM path would not work out of the box.
- **Trailing comments as the ownership mark**: no loader reads them, and an edit can detach
  one from its value or copy it onto another.
- **A second replace-if-unchanged operation beside the migration's helper**, instead of
  parameterizing it: two atomic replacements with their own staleness checks, which can
  drift apart.

Decided by the owner, relayed by the coordinator. The backup per operation, first creation
and recovery follow the coordinator's evidence that the migration helper refuses a second
replacement while its backup exists. The guarded rollback was settled in the triage of
review 10 (F2), by the owner's word, relayed by the coordinator; reverting only the
connection's own values was rejected for the per-value conflict rules it needs, on a path
that runs only on failure. The guarded removal of a created overlay was settled in the
triage of review 16 (F3), by the owner's word, relayed by the coordinator; an exclusive lock
across rollback and edits was rejected, since a seller's editor takes no lock. Where the CLI
runs, its explicit inputs and its refusal before the start (F2), the atomic replacement's
backup path and mode with no backup (F4), and the ownership mark (F6) were settled in the
triage of review 23, each by the owner's word, relayed by the coordinator. The VM Compose
stack's overlay mount and its `.example` (F1), and the chart's rendered configuration as
`--config`, the documented one-off containers and the refusal of an unresolvable path
setting before the start in place of a path map (F3), were settled in the triage of review
36, each by the owner's word, relayed by the coordinator.

### D2 — Acknowledgement in two phases: installed in the window, verified once the storefront runs on the keys

1. **Redeem** with the principal's signature and the client key's proof.
2. **Install** the issued values (D1).
3. **Check** each installed credential from the written file (D9).
4. **Acknowledge `installed`** within the 10-minute window, every credential named, never
   `verified`: the running storefront has not yet loaded them.
5. The seller restarts the storefront (or reloads the Secret).
6. **`connect verify`** acknowledges `verified` only when the running storefront's signed
   status reports the connection it loaded, `[StorefrontConnection.installed] connection`,
   and every credential's check passes again. The storefront reports that connection only
   while every setting the marker owns resolves, over every layer and its environment, to
   the value installed; otherwise it reports none, and logs the differing settings by name. A definitive failure, which ends the
   connection (D10), is only a refusal its authority attributes to the credential itself:

   | Check | Definitive |
   |---|---|
   | `registry_write` | the write-key check's 401 with the code `key_refused` (an unknown or revoked key) or 403 with `key_not_write_scoped` (a key without write scope) |
   | `payments`, `mediation` | the service's authentication refusal: a 401, or the code its vendored contract gives a rejected credential |

   Every other failed check — a 5xx, a 429, a refusal of the operation such as a 403 for a
   payee account that is not the credential's, a transport or a configuration failure — is
   unknown, like a check that got no answer: it changes nothing, is reported with its code
   and action, and the operation stays `verifying` for `verify` to be run again. A definitive
   failure takes precedence over status, being the issuer's word about the key whatever the
   storefront has loaded; a storefront whose status names another connection, or none, only
   withholds `verified`.

`verify` reads the status through the administrator client the CLIs already use, signed as
`[Administrator.credential]` where the configuration names one, otherwise as the storefront
where it is one of `[Identity.administrators]`; with neither, it refuses before contacting
anything, naming the missing administrator identity, acknowledges nothing, and leaves the
operation in its phase. Only the status read is an administrator's: the acknowledgement is
still signed by the storefront's principal with the client key's proof, so the storefront's
authority and the administrator's stay apart.

The storefront's signed system status gains the connection id it loaded, which is no
secret. So a replaced connection's keys are revoked only after the storefront is serving on
their successors. The client key is kept until the `verified` acknowledgement (D8).

Rejected:

- Acknowledging `verified` straight after the local checks, which lets the provider revoke
  a replaced connection's keys while the running storefront still uses them.
- A seller-admitted signed route exposing the loaded connection id, so `verify` signs as the
  storefront alone: a route in both storefronts, and part of the status opened to a role that
  cannot read it today.

Decided by the owner, relayed by the coordinator. The administrator signing of `verify`'s
status read (F8), and a definitive failure told from an unknown one (F3), were settled in
the triage of review 23, by the owner's word, relayed by the coordinator. A definitive
failure narrowed to a refusal attributed to the credential, per check, with its precedence
over status (F2), was settled in the triage of review 36, by the owner's word, relayed by the
coordinator; revoking only when a refusal repeats on a second `verify` was rejected, since it
still revokes a working connection on a persistent misconfiguration.

### D3 — A registry write key is checked without writing, through a new registry route

The registry serves `POST /api/v1/write-access/check`, a signed request with the key as its
bearer, changing no listing, publisher, key or other registry state: all it leaves is the
replay entry every signed request leaves. The write rule's judgement of a presented key — unknown or revoked
refused 401, read-scoped refused 403, write-scoped granted with its key — is one helper:
`admit_write` calls it after its open-mode shortcut, as today, and the check route calls it
unconditionally, so the check judges the presented key whether or not the registry requires
write keys, and both are attributed in the registry's logs by the same code. A check with no
bearer is refused 401. Ordinary writes keep their open-mode behaviour unchanged.

Each refusal of a key states a code in its body beside its detail: `key_refused` (401, an
unknown or revoked key), `key_not_write_scoped` (403) and `key_required` (401, no key),
ordinary gated writes' refusals included. Only an authenticated answer stating
`key_refused` or `key_not_write_scoped` under its status is a definitive judgement of the
key, which invalidates that credential. Every other 401 or 403 — a signature, clock or role
refusal among them — still refuses, publishes and grants nothing, and leaves the operation
held. A success passes only when `granted` is true and `scope` is `write`.

```json
{"granted": true, "scope": "write", "key_id": 7, "write_key_required": false}
```

`write_key_required` reports the registry's mode, so `check` can tell the seller a key is
not currently needed for writes; nothing decides on it. A key that does not grant a write is
refused as a write in the key-required mode would be. `check` and
`connect verify` use it to verify a `registry-write` credential. Against a registry that does
not serve the route, the credential is reported `installed`, not `verified`, naming the
registry: a replacement then waits, and the replaced connection's keys keep working.

Rejected:

- Judging the key by the storefront's next write, since a new seller's storefront may write
  nothing.
- A read probe, which proves no write scope.
- Leaving registry keys `installed` forever, under which no replacement would retire its
  predecessor.
- Admitting the check through `admit_write` as it stands: with write keys not required it
  admits before reading the bearer, so any key would check as granted.
- Judging an explicit bearer in every write even in open mode: it changes what every
  existing open-mode writer sees, outside this change.

The provider leaves checking a registry key without writing to SCM, so the route is this
change's, not split into its own. Decided by the owner, relayed by the coordinator. The
admission in both modes was settled in the triage of review 04 (F3), by the owner's answer.

### D4 — The provider's wire is consumed through its published fixture

The Webapp publishes its storefront-connection wire as a versioned schema and test vectors:
signed requests and responses, client-proof vectors and refusals. SCM vendors that
publication under `contract_data/`, as it does Payments' and Mediation's, and holds its
client to it. No SCM code or test frames or signs a provider message of its own making.
Every part coupled to that wire waits for the reviewed publication; the rest goes ahead
(D16). This coordinates a dependency with the provider and adds no route of SCM's own.

Rejected: an SCM-authored schema of the provider's wire, which would be a second framing
nothing on the producer's side checks.

Decided by the owner, relayed by the coordinator.

### D5 — The Payments and Mediation key is installed only against signed origins

A `paid` connection's `payments` credential is installed only against Payments and Mediation
origins named in the signed seller-services document's `payments` entry, which the
provider's Sell page change adds: as `[Settlement.arkhai_payments].api_key` where the
configured `service_url` is that origin, and as the `api_key` of the `[[DisputeCredential]]`
whose authority is the configured `[[Dispute]]` entry with that origin. A configured origin
other than the signed one is refused, naming both. Until the entry exists, a `paid` connect
is refused, naming the missing entry; an `introductions` connect goes ahead.

Rejected:

- Installing against whatever origin is configured locally, which could send the key to a
  wrong or hostile origin.
- Asking for the origins in the redeem answer, a new route shape.

Decided by the owner, relayed by the coordinator.

### D6 — A connected paid storefront holds paid publication on payout readiness

A storefront whose configuration names an installed connection with `case = "paid"` (D1)
gets an Arkhai payments readiness blocker, `payout_not_ready`, unless it holds a signed
`ready` payout status within its `valid_until`. Contact options and every other mechanism
keep publishing. This change owns the hold; approving an offer before publication is
`retain-compute-publication-approval`'s, a planned change on its own branch (D13).

**One status source: the `payout-status-probe` loop.** Readiness is evaluated per
publication candidate, per status read and at startup, so, as Alkahest's chain probe does,
the status is read apart from readiness. The client kit (D11) supplies the probe, and each
storefront composition registers it as its `payout-status-probe` lifecycle loop only when its
marker says `case = "paid"`, with the pause and explicit step every storefront loop has. A
step resolves the connection service's origin and principals from the seller-services
document the public `[StorefrontConnection]` section pins (D7), through the same verifier as
the CLI, keeping a verified document until its validity ends; asks the service for payout
status, signed by the storefront's principal, every call bounded by a timeout; verifies the
answer under those principals; and keeps the result with the time it was taken, by an
injected clock. The loop's timer steps once per configured probe interval, 30 seconds by
default, and also a probe timeout plus a clock margin before a held `ready` stops being
trusted, so a service answering within its timeout renews a valid `ready` before it lapses.
It never steps sooner than one interval after its last step, whatever that instant
computes, so a `ready` valid for less than the timeout and twice the margin brings no loop
against the service. The probe's interval, timeout and clock margin are settings of
`[StorefrontConnection]` (D7). The probe's last result is the one answer two readers judge:

- **Readiness.** Arkhai payments' preflight reads the last result through the readiness
  resources the compositions already pass, and calls nothing, so payments readiness still
  contacts nothing during readiness.
- **Acceptance.** Each composition's acceptance hook reads the same result synchronously.

A `ready` is trusted only until its `valid_until` less the clock margin, whether or not the
loops are held; past that it is expired, and an expired one is never trusted. The
`valid_until` is the connection service's instant, judged on the storefront's clock, and
the storefront is the party whose safety rests on it — it accepts no paid deal without
current readiness — so it covers the difference between the two clocks with the stated
margin, 60 seconds by default (`adversarial-design.md`, "Where two clocks must agree, the
party that depends on it covers the difference"). A `ready` that arrives already past its
`valid_until` less the margin is not trusted either: its blocker is `reachability` with its
own code, saying the service's validity is shorter than the margin, so the operator sees the
cause and can lower `payout_clock_margin_seconds`, and the listing is held as in an outage.

The blocker states its kind from its cause, as "Readiness blockers state their kind"
requires; this change adds the kind `authority` there, for a blocker an authority the
mechanism depends on states, under its signature, after it was reached, and which the seller
clears at that authority rather than in the storefront's configuration. Publication rules a
mechanism out on an `authority` blocker as on a `configuration` one, and otherwise treats the
blocker as it treats any mechanism's:

| Cause | Kind | An open listing left with no other option |
|---|---|---|
| A signed `pending`, `incomplete` or `error` answer | `authority` | Closes as `no_settlement_option`, reopening under the same identity on the first cycle after a `ready` |
| No `[StorefrontConnection]` section; a document that fails its signature or names another environment | `configuration` | Closes as `no_settlement_option`, reopening under the same identity once the configuration is corrected and a `ready` read |
| No answer; a `ready` past its `valid_until` with no fresh one; a `ready` that arrives already untrusted, under its own code; a document that cannot be fetched or is served past its validity; no probe yet since start | `reachability` | Held on its last-published terms, as during an outage of the Payments service |

So a known not-ready status withdraws the paid option, and an unknown one publishes no new
paid option and holds an open listing as any outage does. A listing that also carries another
option drops its paid option on refresh either way.

**Acceptance is gated.** A held listing still negotiates, so the hold alone would let a buyer
book a paid deal while payout status is unknown. A storefront with a `paid` connection
accepts no deal settling through Arkhai payments unless the probe's last result is a signed
`ready` still trusted; without one it refuses with `payout_not_ready`, which the buyer may
retry. Every other mechanism's acceptance, and every storefront without a `paid`
connection, is unchanged.

The refusal is a typed one. The negotiation runtime gains a retryable refusal beside
`NegotiationUnavailableError`, which the acceptance hook raises; both storefronts'
controllers answer it 503 with `error` `payout_not_ready`, the deal's mechanism and a hint
that the seller's payouts are not currently confirmed; the negotiation is left open and
unchanged, so the buyer may accept again; and the storefront client classifies it as a
retryable refusal. The accept route records its outcome for exact retry, so an exact retry,
the same request id and body, is answered with the same 503: a retry of a `payout_not_ready`
acceptance is a new acceptance request with a new request id, which is judged afresh, and
the client's classification says so. A signed `pending` and an unknown status are answered alike: the buyer
learns only that paid settlement is not available now, never the seller's payout state.

- **No marker, or `case = "introductions"`:** no status is read and Arkhai payments
  readiness is judged as before, so every manually configured storefront is unchanged.
- **A malformed marker** — a missing connection id or an unknown case: the storefront refuses
  to start, as for any invalid configuration.
- **A `paid` marker whose service cannot be resolved:** Arkhai payments is unready with
  `payout_not_ready`, of the kind the table gives its cause.

Rejected:

- A hold applied to every storefront, which would stop every manually configured paid
  seller, who has no connection to ask.
- A payout-specific publication branch that closes a paid-only listing on any
  `payout_not_ready`, an outage included: it adds a reconciliation branch to
  `storefront-publication`, treats a connection-service outage unlike a Payments outage, and
  closes and reopens the listing around every outage; the acceptance gate already keeps an
  unknown status from taking a paid booking.
- Labelling every `payout_not_ready` `configuration`, which closes the listing on an outage
  but tells the operator to fix a configuration that is not at fault.
- Labelling a signed known not-ready status `configuration`, its cause being the service's
  state of the seller's payouts, which no configuration edit clears; or widening
  `configuration`'s definition to cover it, which makes that misnomer official.
- Keeping two kinds and closing a paid-only listing on a signed known not-ready status by a
  payout-specific publication rule, which puts one mechanism's detail into a classification
  that otherwise reads only kinds.
- Asking the service from inside the preflight, which calls it once per candidate per
  cycle while payouts are not ready, and leaves the synchronous acceptance hook to block on
  the network or judge another answer than publication did.
- A coalesced, time-bounded read on demand shared by both readers: it needs its own
  concurrency control and retry budget, its refresh follows whatever else asks, and a
  stalled service shows as slow negotiation rather than as a blocker.
- Revising the general reachability hold, which changes every mechanism's outage behaviour.
- A runtime descriptor the CLI copies into the overlay — the service origin and trusted
  principals beside the marker: a second copy of the document's trust material, stale
  without warning when the service rotates its principals or moves, curable only by running
  `connect` again.
- Stepping the probe only when a held `ready` reaches its `valid_until`: the status lapses
  before its renewal is asked for, so every expiry the interval misses brings a brief
  reachability hold and refused paid bookings, and the two clocks' difference is left
  unstated.
- Refusing a paid acceptance through the existing `NegotiationUnavailableError`: the buyer
  is told `listing_source_unavailable`, the wrong cause, and cannot tell it from a listing
  to abandon.
- Refusing at startup a clock margin that cannot fit a stated minimum validity: the
  storefront cannot know the service's validity at startup, so it would refuse a working
  configuration or let the case through anyway.
- Declaring the accept route's 503 outcomes unrecorded, so an exact retry is judged again:
  it weakens, for one refusal, the recorded outcome every recorded route relies on so that a
  lost reply never takes a deal twice.

Decided by the owner, relayed by the coordinator. The marker's case and the storefront's
resolution of the service were settled in the triage of review 04 (F1), by the owner's
answer; the blocker's kind by cause and the acceptance gate in the triage of review 10 (F1),
by the owner's word, relayed by the coordinator; the `authority` kind in the triage of
review 16 (F1), and the probe loop as the one source both readers judge in its F2, each by
the owner's word, relayed by the coordinator. The refusal's wire form (F9) and the probe's
clock margin and settings (F10) were settled in the triage of review 23, by the owner's
word, relayed by the coordinator. The probe's floor of one interval and the short-validity
`reachability` code (F4), and a retry being a new acceptance request (F7), were settled in
the triage of review 36, by the owner's word, relayed by the coordinator.

### D7 — The connection service is found from a configured, pinned document

A public `[StorefrontConnection]` section names the seller-services document, the
environment, and the directory principals that sign it, with no packaged default:

```toml
[StorefrontConnection]
service_document     = "https://arkhai.io/.well-known/arkhai/seller-services.json"
environment          = "prod"
directory_principals = [{ scheme = "ed25519", identifier = "3aYk…Lp0" }]
payout_probe_interval_seconds = 30   # the payout-status-probe's interval (D6)
payout_clock_margin_seconds   = 60   # a `ready` is trusted until valid_until less this (D6)
```

The probe also has a timeout setting bounding each call to the service. The three probe
settings are read only by a storefront with a `paid` connection; the interval and margin
default as shown, and the timeout's default and all three names are planning's to set in
the capability's `configuration.md`.

The CLI accepts the document only when its signature verifies under a configured directory
principal, it is within its validity, and its environment is the configured one; it takes
the service origin, verification URI and service principals from it, and ignores services
it does not know. Nothing is taken from a registry. The running storefront reads the same
section and resolves the service the same way for a `paid` connection's payout status (D6);
the verifier is the client kit's (D11).

Follows the buyer's `[Account] issuer`. Decided by the owner, relayed by the coordinator.

### D8 — Local custody of the client key and the connection's state

The client key is generated exclusively as an owner-only `secret_file.v1` credential beside
the overlay and deleted after the `verified` acknowledgement, or when its connection ends.
The start's polling credential, the device code, is kept the same way, in its own
owner-only file beside the client key, and deleted with it; redeeming also needs the client
key's proof.

Each operation keeps an owner-only JSON state record beside them — the connection id,
service origin, environment, case, registries, `replaces`, its phase, the request in
flight, and, once the overlay is written, the digest of the bytes it wrote and whether it
created the file (D1) — from which `--resume` continues. The record is written ahead: before any request is
sent, the operation, its request id and its canonical body are written atomically, and the
phase advances only once the reply is handled, so `--resume` re-signs and sends exactly that
request, never a new one, and nothing is redeemed twice. The phases are `starting`,
`started`, `redeeming`, `installed`, `acknowledging`, `acknowledged` (installed),
`verifying` and `verified`, and, after a definitive verification failure rolled the
overlay back (D10), `disconnecting`, which owes the provider that connection's disconnect.

- **An interrupted start.** The provider refuses a repeated start, so a record left in
  `starting` resumes as a new connection; the orphaned approval expires.
- **An approval awaited.** A record left in `started` keeps polling on `--resume`, however
  long ago it started: nothing has been issued, so no window has run. The provider's answer
  to the poll ends it — an approval expired or denied is reported as that, never as a lapse —
  and the CLI keeps no expiry of its own.
- **Past the window, before the `installed` acknowledgement.** The provider's 10-minute
  window runs from issue and governs only the arrival of the `installed` acknowledgement.
  Once it has passed, an operation in `redeeming`, or in `installed` with its acknowledgement
  not yet sent, sends nothing more on `--resume`: the provider has revoked what it issued,
  so the CLI reports the connection lapsed, rolls the overlay back if it was written, as
  D1's guarded rollback allows, and tells the seller to connect again. The CLI judges the
  window from the instant the issuing request was written ahead, which precedes the issue,
  and keeps that instant across exact retries: its own window never runs past the
  provider's ten minutes or a deadline the provider states.
- **An acknowledgement in flight.** An `installed` or `verified` acknowledgement whose reply
  was lost has an unknown outcome, never a failed one. `--resume` sends it again as its
  recorded exact retry, at any time, and acts on the outcome the provider recorded: recorded,
  the phase advances; refused as lapsed, the operation takes the lapse above; unanswered,
  nothing changes and the command is repeated.
- **After the `installed` acknowledgement.** `acknowledged` and `verifying` never lapse:
  `--resume` continues them through `connect verify`'s steps (D2), and `disconnecting` by
  sending its recorded disconnect again until the provider answers.
- **The case is kept.** A lapsed or uncertain operation keeps its original case: a `paid`
  one is reported and reconnected as `paid`, never as `introductions`, and a `paid`
  storefront's payout hold (D6) stays closed.

Neither file nor the record holds an issued secret, which lives only in the overlay.

Rejected:

- A provider retry operation derivable from the stored state, a change to the provider's
  wire, which SCM consumes as published (D4).
- A lapse in every phase past the window: it rolls back connections whose keys the provider
  holds live, restores a replaced connection's revoked keys after a lost `verified` reply,
  and takes a lost acknowledgement for a failed one (`adversarial-design.md`, "An unknown
  outcome is neither success nor failure").
- Ending an acknowledgement in flight past the window by a disconnect and a rollback: it
  discards a connection that may have succeeded, and after a lost `verified` reply leaves
  the seller with none.

Follows `market-storefront administrator create-key`. Decided by the owner, relayed by the
coordinator. The write-ahead request, the device code's custody, the phases and the lapsed
case were settled in the triage of review 04 (F2), by the owner's answer; the lapse scoped
to the phases before the `installed` acknowledgement and the exact retry of an
acknowledgement in flight (F1), and the `disconnecting` phase (F3), in the triage of review
23, by the owner's word, relayed by the coordinator. The window scoped to the phases after
issue, with `started` ended by the provider's answer to the poll (F5), was settled in the
triage of review 36, by the owner's word, relayed by the coordinator; recording the
approval's expiry and judging it on the local clock was rejected, since the poll's answer
already says it.

### D9 — `check` probes without writing, and reports its result as the storefront's claim on `--report`

`check` runs the existing Payments and Mediation access checks, the settlement preflight,
the registry write-key check (D3), the storefront endpoint's reachability and, for a paid
connection, payout status. The Payments check reads the balance of the payee account
`--account` names, and is `not_run` without it. The Mediation check reads with each
configured Mediation credential on its own, under its full binding. The endpoint check
passes only on a health response stating its status and checks. These probes are
observational: none changes any authority's state, and a signed probe leaves only the
replay entry every signed request leaves. `check` judges only the files `--config` and
`--secrets-file` name, over the packaged defaults and the environment, and refuses before any
check an input it cannot read or the loader would not read as named; it asks no write access
of them. A loader control in the environment or a named file, a value naming a file for the
loader to read, and a `dynaconf_hooks.py` beside a named file, which the loader would run,
are refused by name, the controls as a class since the loader's releases differ in which of
them change what is read; a path setting, the VM `base_url` or a credential file stated as
anything but text is refused by name; and a configuration that does not resolve into the
storefront's settings is refused with no value. The loader's additions stay the running
storefront's, and a named-file run's refusal keeps it from judging files nobody named. It
starts no other program. The endpoint is `--storefront-url`, else the configuration's
`base_url`, packaged default included; a `{ZEROTIER_IP}` template with no `--storefront-url`
is `not_run`, since filling it runs `zerotier-cli`. Bare metal's settlement preflight also
reads the storefront's database,
read-only: a database not at this image's migrations, or absent where the command runs, or a
custody keyset lacking a stored contact's key, fails `settlement` and the run, every other
check still reported. It opens only a rollback-journal database, judged from the file's
header: a read-only open of a WAL database can create files beside it. Run bare, `check` writes nothing of its own anywhere, as an operational command run bare
does (`operational-commands.md`, "An operational command changes nothing when run bare").
With `--report`, for a connected storefront, it then sends its result as
`arkhai.storefront-connection-checks.v1`, which the provider keeps as the storefront's
claim; that report is its one write, and it changes nothing at the registry, Payments,
Mediation or the storefront. The seller documents give `check --report` as the seller's one
explicit reporting step. It prints one JSON document that carries no secret: every check's
result and a `report` entry — `sent`, `failed` with its code, `not_run` for a storefront
with no connection, or, run bare, `not_requested` with the report it would send. It exits 1
on any failed check or a failed report, still printing every check's result. The vocabulary of check names, codes and actions is SCM's, stated in the
`seller-connection` specification; a check not run is `not_run`, never `ok`.

The lifecycle runs the checks it is given (D11): a port mapping each check name to an
operation returning a typed result — its name, `ok`, `failed` or `not_run`, its code and
action, and no secret. A check the composition does not supply, or that does not apply, is
`not_run`.

Rejected:

- Reporting through a separate command, which keeps `check` strictly read-only but adds a
  step for the seller.
- Reporting on every bare `check`, as review 10's triage first settled it, under an exception
  to the operational-commands rule declared beside the capability: it keeps the provider's
  claim fresh for a seller who never passes the flag, but a flag meets the need at the cost
  of one argument, so the rule's need for an exception is not met.

Decided by the owner, relayed by the coordinator. The probes' and the report's separation,
and the report's outcome and exit status, were settled in the triage of review 10 (F3), by
the owner's word, relayed by the coordinator; the report put behind `--report` (F6) in the
triage of review 23, by the owner's word, relayed by the coordinator, revising review 10's
report on every run.

### D10 — Replace and disconnect

- **Replace.** `connect --replace` starts a connection naming the current one as
  `replaces`, installs over the old values with its own backup (D1), and acknowledges as D2
  says. A check that fails before the `installed` acknowledgement rolls the overlay back as
  D1's guarded rollback allows and acknowledges nothing, so the replacement lapses, the
  provider revokes its keys, and the replaced connection keeps its own.
- **A definitive failure after `installed`.** Once `installed` is acknowledged, nothing
  lapses. When `connect verify` finds a credential refused definitively, as D2's table
  defines it — a first connection or a replacement — the CLI rolls the overlay back as D1's
  guarded rollback allows, restoring a replacement's predecessor, whose keys are still live,
  first; then writes the `disconnecting` phase and the disconnect of this connection ahead
  (D8), and sends it, repeating it on `--resume` until the provider answers. Where the
  storefront's status had named this connection, the CLI's report tells the seller to
  restart the storefront onto the restored values, since it is serving on keys the
  disconnect revokes. When the rollback finds the overlay edited, it reports the conflict
  and sends nothing until the seller resolves it and runs the command again. Any other failed
  check is unknown: nothing changes, and the operation stays `verifying` (D2).
- **Disconnect.** `disconnect --connection <id>` names its target, and is refused without
  it, or with an id the overlay's marker does not name. Run without `--apply`, it reports
  what it would do — the connection, the credentials the provider would revoke, and the
  overlay values it would remove — and changes nothing. With `--apply` it sends the signed
  disconnect first, and removes the connection's values from the overlay only once it
  answers `revoking` or `disconnected`: the values its ownership mark lists whose digest
  still matches (D1), naming and leaving any the seller has since changed. A connection
  service that cannot be reached changes nothing locally, and the command is repeated.

Rejected:

- Leaving a definitive failure after `installed` to the seller, with no rollback: the overlay
  keeps a key that fails its check, and a first connection stays live and orphaned unless
  the seller acts.
- Disconnecting before the rollback after a definitive failure: a replacement's keys would
  be revoked while the overlay still holds them, and a rollback conflict would leave revoked
  keys in the seller's file.
- A bare `disconnect` acting on the marker's connection: a command pasted from another
  seller's notes, or run against the wrong file, would revoke a working connection.

Decided by the owner, relayed by the coordinator. The definitive failure after `installed`
(F3) and `disconnect`'s named target and preview (F6) were settled in the triage of review
23, by the owner's word, relayed by the coordinator. The definitive failure narrowed per
check, with the restart told in the report (F2), was settled in the triage of review 36, by
the owner's word, relayed by the coordinator.

### D11 — Package placement

A thin client kit holds the vendored contract (D4), the seller-services verifier (D7) and
the connection service's client, as `kit/arkhai-payments` holds Payments'. The lifecycle —
install, state, verification and readiness — goes in `core/storefront`, which knows no
mechanism (its scope is empty), and both seller CLIs register thin commands, as
`administrator` does. The lifecycle calls the client kit and the registry client, both
scoped to nothing, directly; it reaches the Payments and Mediation access checks and the
settlement preflight only through the checks port (D9), whose adapters each CLI's
composition supplies over the calls it already makes. The check of each configured
Mediation credential under its own binding is `kit/arkhai-mediation`'s, which both CLIs'
adapters call. The client kit also supplies the
`payout-status-probe` (D6); each storefront composition registers it as a lifecycle loop,
hands its last result to Arkhai payments' readiness as a readiness resource, so
`kit/arkhai-payments` gains no dependency on the client kit, and reads it in its own
acceptance hook. The retryable `payout_not_ready` refusal (D6) is a type of
`kit/negotiation-runtime`, beside its other refusals, which both storefronts' controllers
map and the storefront client classifies. The atomic replacement's backup path and mode
with no backup, and the guarded removal (D1), are `market_config`'s, and so is the
explicit-layers resolution D12 uses: the storefront's layer files named as paths, with the
secret overlay as one of them or held in memory, and the environment, which both
storefronts' settings sources accept beside their fixed XDG files. `make
check-architecture` holds the
import half of this placement; that the adapters live in the compositions is review's to
hold.

Rejected: the concrete lifecycle in a compute-family specialization, which would give
neutral logic a scope it does not need; should the two compositions' adapters grow alike
beyond thin wrappers, a shared adapter in a compute-family package, with the lifecycle
staying in core.

Decided by the owner, relayed by the coordinator. The checks port and the adapters'
placement were settled in the triage of review 04 (F4), by the owner's answer; the
explicit-layers resolution's placement (F3) in the triage of review 36, by the owner's word,
relayed by the coordinator.

### D12 — Manual setup and manually owned values are kept

A manually configured storefront works as before, and no staff path changes. The CLI never
overwrites a value it did not install, and judges that against the configuration the
storefront will read, not the overlay file alone. Before the start, it builds the candidate
overlay in memory and resolves the storefront's configuration through the storefront's own
loader, over `market_config`'s explicit-layers resolution (D11) — the public file, the
candidate overlay, and the environment the CLI runs in — and
refuses, naming the setting, its layer and its form and never its value, when:

- the resolved configuration fails validation, such as an `api_key` the connection would
  install beside an `api_key_env` the public file states;
- a credential the connection would install is already stated in another layer or form,
  such as a public `[[DisputeCredential]]` for the same authority;
- the overlay's list would drop a lower layer's entries — no loader of either storefront
  drops one today, since both concatenate lists, so this guards a loader that would;
- the overlay states one registry's key under two spellings of its URL; or
- the overlay already holds the key with no matching entry in the connection's ownership
  mark (D1), unless the seller passes `--replace-manual`, when it is replaced where it
  stands, under the seller's spelling of a registry's URL, and its old value goes to the
  operation's backup.

`--replace-manual` covers only a value in the overlay; a value in another layer is the
seller's to remove, since the CLI writes only the overlay. The CLI cannot see the running
storefront's own environment, such as a chart's environment values; a conflict there makes
the storefront refuse to start, or resolve an owned setting to another value, so its status
does not name the connection and `connect verify` acknowledges nothing (D2). The CLI asks the provider to revoke nothing it did not
issue.

Rejected: judging the overlay file alone with two named checks, `api_key_env` for Payments
and a lower layer's `[[DisputeCredential]]` for the same authority: it hard-codes today's
forms and misses a validation failure the loader would find.

Decided by the owner, relayed by the coordinator. The judgement over the resolved
configuration (F5) was settled in the triage of review 23, by the owner's word, relayed by
the coordinator.

### D13 — Connecting never publishes

No step of `connect`, `verify`, `check`, replace or disconnect writes a listing. Approving
an offer before its first publication is not this change's: it is
`retain-compute-publication-approval`'s, planned on its own branch and not yet on this
change's base. Its operator mode publishes a new listing only once an operator approves its
exact terms.

A paid option D6's hold withdraws returns as any mechanism's option returns, on the first
publication cycle after its mechanism is ready again; this change adds no path of its own
for its return. That change governs the return: it rules a mechanism out on a configuration
or an `authority` blocker, so the option is withdrawn without approval. In operator mode, a
withdrawn option whose mechanism returns publishes again only on a fresh approval, of its
key's current withdrawal epoch. The two meet at the `authority` kind this change adds,
which that design already names, and whichever lands second reverifies.

Decided by the owner, relayed by the coordinator. The coordination of the withdrawn paid
option's return was settled in the triage of review 10 (F1); recording it as an unowned gap
rather than with a change this repository does not hold (F7), in the triage of review 23,
by the owner's word, relayed by the coordinator. Once that change existed, the triage of
review 36 (F6) checked it against the gap and cited it as its owner, removing the gap's row,
by the owner's word, relayed by the coordinator.

### D14 — Compatibility

The commands, the `[StorefrontConnection]` section, the status field, the readiness
blocker, the blocker kind `authority`, the `payout-status-probe` loop and its settings, the
`payout_not_ready` refusal and its answer, the ownership mark and the registry route are all
new against `marketplace-v0.5.0`, so no migration or compatibility path is needed;
only a storefront with a `paid` connection reports an `authority` blocker, and publication's
classification already rules a mechanism out on any blocker that is not `reachability`.
The atomic replacement's backup path and mode with no backup are new parameters whose
defaults keep the settlement migration's calls as they are. The VM Compose stack's new
secret overlay mount names a variable that must be set, so an operator of that stack who
updates it creates the overlay from its `.example` — empty of values where they have none —
and names it, or the stack refuses to start, naming the variable; the seller quickstart
says so, and nothing in a running storefront changes. A storefront configured without
a connection reads its configuration as before. A registry older than D3's route leaves registry keys `installed`
(D3). A storefront older than this change ignores `[StorefrontConnection]` and its marker,
so it reports no connection, which keeps `connect verify` from acknowledging `verified`, and
holds no paid publication on payout readiness: a seller who connects `paid` on it publishes
paid options without the hold until the storefront is upgraded. That is accepted, since the
hold is new and the older storefront behaves as it does for a manual configuration.

Decided by the owner, relayed by the coordinator.

### D15 — Test levels and doubles

Provisional, for planning and review to confirm:

- **Unit:** the overlay merge and its refusals, the guarded rollback (an unchanged overlay
  restored, a created file removed, an edited overlay refused with its backup kept), the
  guarded removal (an edit landing before the rename, and a new file at the path after it,
  each refused with a conflict and nothing lost), the atomic replacement writing the
  per-connection backup on install and no backup on restore, with the migration's default
  unchanged, the state record and its write-ahead phases, the check vocabulary and
  `not_run` for a check not supplied, the installed marker's validation and its ownership
  mark (a listed value whose digest matches, one the seller changed, one not listed), the
  judgement of manual values over the resolved configuration (`api_key_env` in the public
  file, a public `[[DisputeCredential]]` for the same authority, a lower layer's list the
  overlay would drop), the explicit-layers resolution over named files and an overlay held
  in memory, matching what the storefront's own loader reads from its fixed files, the
  definitive-failure table (a registry 401 and 403 definitive; a Payments 500, 429 and
  wrong-account 403 unknown), the payout blocker's kind for each cause, and an `authority`
  blocker ruling its mechanism out.
- **Integration:** the registry route on SQLite and PostgreSQL, in both write-key modes,
  for a write-scoped, unknown, read-scoped and revoked key and a missing bearer; the payout
  blocker read from the `payout-status-probe` loop, for a `paid` marker, an `introductions`
  marker, no marker, and an unresolvable service document; with an injected clock and
  explicit steps, the transitions pending to ready, ready to expired (read as
  `reachability`, the loops held or not), a `ready` read as expired by the clock margin,
  a renewal completing before trust ends, a `ready` whose validity is shorter than the
  timeout and twice the margin (no step sooner than one interval after the last, and the
  short-validity `reachability` code), and an outage to recovery, the preflight calling
  nothing; a published paid-only listing that closes when its status turns `pending` and is
  held when the service stops answering; and, during that hold, a paid acceptance refused
  with `payout_not_ready` and, after a step reads a fresh `ready`, an exact retry of that
  acceptance answered the same recorded 503 while a new acceptance request is accepted;
  both storefronts' controllers answering that refusal 503 `payout_not_ready` with the
  negotiation left open, for a signed `pending` and an unknown status alike, and the
  storefront client classifying it as retryable by a new request; and the VM Compose stack's
  storefront, with its secret overlay mounted, reporting the installed connection in its
  status.
- **Application integration:** both CLIs against a double of the connection service whose
  every message comes from the vendored vectors (D4), with VM and bare-metal fixtures, through
  missing, expired and denied approval, a `started` operation resumed more than ten minutes
  later that keeps polling and reports the provider's expiry, not a lapse, an interrupted
  start, a lost redeem reply, an
  interrupted install, a lost acknowledgement, a resume past the window before the
  `installed` acknowledgement, a lost `installed` reply resumed past the window, a lost
  `verified` reply, a resume in `verifying` past the window, a definitive verification
  failure after `installed` (rolled back, then disconnected, the report telling the seller
  to restart where status named the connection), an unknown check result at `verify` that
  changes nothing, a Payments 500 and a wrong-account 403 at `verify` that each change
  nothing, a disconnect resumed after the provider did not answer, a
  rollback after the seller edited the overlay, a duplicate acknowledgement, a failed
  replacement, an unreadable configuration, an unwritable overlay, and a host run whose
  configuration's `ca_bundle_path` names an unresolvable container path, each refused before
  the start, a chart seller's rendered `storefront.json` given as `--config`,
  `verify` with no administrator identity refused and an unlisted storefront principal
  answered 403, a bare `check` that sends nothing, a bare `disconnect` and one with a
  mismatched `--connection` that change nothing, a `check --report` whose report fails,
  and `disconnect --connection <id> --apply`.

No live provider, account, registry or credential operation, and no full VM run while the
integrated Webapp validation uses the VM.

Decided by the owner, relayed by the coordinator.

### D16 — Implementation cadence

Two rounds, each reviewed before the next:

1. **Round 1, two sessions, coupled to nothing of the provider's.** First, the registry
   write-key check route (D3) and the status field (D2). Second, the install, backup and
   resume machinery (D1, D8, D12) — the atomic replacement's backup path and mode with no
   backup, the guarded removal, the explicit-layers resolution in `market_config` and both
   storefronts' settings sources, the ownership mark, the CLI's explicit inputs and its
   refusals before the start, an unresolvable path setting among them, and the judgement of
   manual values over the resolved configuration — the VM Compose stack's secret overlay
   mount with its `.example`, and `check` (D9), read-only when run bare.
2. **Round 2, two sessions, once the provider's reviewed fixture is published (D4).**
   First, the client kit, discovery, and `connect`, `verify` with its administrator-signed
   status read, replace, the definitive failure after `installed` as D2's table defines
   it, and `disconnect` with its
   named target and preview, in both CLIs (D2, D5, D7, D10, D11). Second, the payout hold
   (D6) — the `authority` kind, the `payout-status-probe` loop with its settings and clock
   margin, both its readers, and the typed `payout_not_ready` refusal in the runtime, both
   controllers and the storefront client — the `check --report` report, and the documents,
   among them where the CLI runs in each deployment — the one-off container for Compose
   and for the chart, and the chart's rendered `storefront.json` as `--config` — and
   `check --report` as the seller's reporting step.

Decided by the owner, relayed by the coordinator.

## Questions a design answers

| Decision | Authority | Others hold | If it lies or stops |
|---|---|---|---|
| Whether the storefront connects | The seller, approving in the signed-in web app | The CLI shows the code to compare | Denial or expiry installs nothing |
| Which keys are valid | Their issuer: the registry, the payments service | The overlay holds a copy | A key that fails its check is never acknowledged `verified` |
| Where a key may be used | The signed seller-services document | The local configuration names an origin | A configured origin other than the signed one is refused (D5) |
| Payout readiness | The payments service, through the connection service's signed answer | The storefront's `payout-status-probe` result, read by its blocker and its acceptance gate | A known not-ready status withdraws the paid option; an unknown or expired one publishes no new paid option and holds an open listing as any outage does; either way no paid deal is accepted (D6) |
| What the storefront runs on | The running storefront's signed status | The CLI's state record | No `verified` acknowledgement until status names the connection (D2) |

## Risks / Trade-offs

- A chart seller who no longer holds the files their Secrets were built from exports the
  storefront's overlay and credential to run the CLI (D1), until a Secret writer exists, and
  runs it in a one-off container of the storefront's image, so needs Docker where they run
  it; a host-installed CLI works only where the configuration's paths are host paths.
- A definitive verification failure after `installed` — only a refusal its authority
  attributes to the credential (D2) — revokes the connection; one the seller
  edited the overlay around waits, its keys live, until the conflict is resolved (D10).
- A secret overlay edited by hand and by the CLI can be changed between reads; the stale
  original is refused and the operation repeated. An overlay edited after installation
  blocks an automatic rollback, which the seller then resolves by hand from the kept backup
  (D1).
- During a connection-service outage a paid-only listing stays advertised but takes no paid
  booking (D6).
- A seller who never runs `connect verify` stays `installed`; a replacement then never
  retires its predecessor, whose keys keep working.
- A dedicated write key can be used by any signer that holds it until
  `bind-registry-write-keys-to-principals` lands.
- A paid connection waits on the provider's signed `payments` entry (D5), and every
  connection waits on a registry being issuable at the provider.

## Migration Plan

None: every form is new (D14). Rollback is the previous release, which ignores
`[StorefrontConnection]`, serves no write-key check, and keeps using whatever keys the
overlay holds.

## Open Questions

- **A Kubernetes Secret writer.** Revisit when chart sellers ask to connect without exporting
  their Secrets' overlay and credential and loading the written overlay back (D1). It stays
  an explicit open question, kept so by the triage of review 23 (F2).
