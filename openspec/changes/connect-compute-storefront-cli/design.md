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
- **Where the deployments keep the storefront's files.** An operator deploys through the
  charts, never a Compose stack (`compose-stacks.md`). The chart renders its public
  configuration as `storefront.json` into a ConfigMap and mounts the overlay and the
  credential from Secrets, all read-only. A path-valued setting, such as a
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
  which the chart mounts read-only from a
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
answer carries its own `valid_until`, never later than the `read_at` plus 60 seconds the
payments service signed the status it relays with (D17); its states, and that it carries
`read_at`, are read from the provider's reviewed vectors (D4), which are not yet published,
and nothing here assumes a minimum validity. Discovery is a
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

- **The chart:** the local files the seller built the storefront's Secrets from, and, as
  `--config`, the release's rendered `storefront.json`, exported from its ConfigMap or
  rendered by `helm template` from the release's values. A seller who no longer holds the
  Secrets' files exports their current overlay and credential first, and loads the written
  overlay back into its Secret, a documented step; the export is the cost of having no
  Secret writer (Open Questions). The documented run is a one-off `docker run` of the
  release's storefront image with those files mounted at the chart's paths.

The chart is the one operator deployment, VM and bare metal alike; the repository's
Compose stacks serve the end-to-end lanes and local development, and no seller procedure
names one. In the documented run, every path the configuration names resolves as it does for the
storefront. A CLI installed on the host remains possible where the configuration's paths are
host paths.

The client key, the device code and the state record are kept beside the overlay (D8).
Before it starts a connection, the CLI refuses, naming each, a public configuration it
cannot read, an overlay, or a directory beside it, it cannot write, a directory beside the
overlay that another user owns or that its group or others can write, a public
configuration and an overlay that are one file, and any path-valued
setting the run reads — a `ca_bundle_path` among them — that does not name a readable file
where the CLI runs, so no approval is asked for what cannot be installed or checked. It
refuses too, before the loader reads anything, whatever would have the loader read something
else than the files named: its control variables and keys, a value naming a file for it to
read, and a `dynaconf_hooks.py` beside a named file (D9). It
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
36, each by the owner's word, relayed by the coordinator. The merge of `dev` retired the
operator Compose stacks, and with them the Compose run and the VM stack's overlay mount
settled there: the chart is the only operator deployment. Settled in the triage of review
151 (F2), by the owner's word. The committed `storefront.secrets.toml.example` stays.

### D2 — Acknowledgement in two phases: installed in the window, verified once the storefront runs on the keys

1. **Redeem** with the principal's signature and the client key's proof.
2. **Install** the issued values (D1).
3. **Check** each installed credential from the written file (D9). Payout readiness is no
   credential check: it belongs to the running storefront (D18), so neither acknowledgement
   waits on it.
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
authority and the administrator's stay apart. Where there is no usable URL to read it at
(D18), `verify` likewise refuses before contacting anything and keeps its phase.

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
gets an Arkhai payments readiness blocker, `payout_not_ready`, unless its probe's last
result is a payout status the connection service signed as ready and which is trusted now,
under the clock rule of D17. Contact options and every other mechanism keep publishing. This
change owns the hold; approving an offer before publication is
`retain-compute-publication-approval`'s, a planned change on its own branch (D13).

**One status source: the `payout-status-probe` loop.** Readiness is evaluated per
publication candidate, per status read and at startup, so, as Alkahest's chain probe does,
the status is read apart from readiness. The client kit (D11) supplies the probe, and each
storefront composition registers it as its `payout-status-probe` lifecycle loop only when its
marker says `case = "paid"`, with the pause and explicit step every storefront loop has. A
step resolves the connection service's origin and principals from the seller-services
document the public `[StorefrontConnection]` section pins (D7), through the same verifier as
the CLI; asks the service for payout status, signed by the storefront's principal; verifies
the answer under those principals; and keeps the result with the time it was taken.

**The schedule.** The loop's timer starts one step per probe interval, 30 seconds by
default, the first at startup. One probe budget, 10 seconds by default, bounds the whole
step: the document's fetch, the status request, and any retry within it. Every request is a
fresh one under a new request id, and an answer to an earlier request is never used. A
verified document is kept until its validity ends and fetched again before then, so most
steps make one call.

**Only the last result counts, but for an authenticated negative it cannot be ordered
after.**

- **A failed step ends trust at once.** A missed answer, an answer that does not verify or is
  outside the contract, or a failed trust or clock check replaces a held ready status: new
  paid work is held until a later step reads fresh evidence that passes. No failure leaves an
  earlier ready status trusted.
- **An authenticated negative ends trust at once.** That is a signed state the provider's
  reviewed vectors define as payouts not being ready. A generic error, a refusal of the
  request, and a transport failure are never read as one: they say nothing of the seller's
  payouts.
- **A negative dominates until a ready status is unambiguously later.** Each instant is
  within *P* of the true time (D17), so a ready and a negative status whose instants are
  within twice *P* of each other cannot be ordered, and the negative wins. After a negative,
  a ready status counts only when a fresh step reads one later than it by more than twice
  *P*; a failed step in between does not clear it. The order is taken from instants the
  producer's reviewed ordering contract signs, never inferred from arrival or signing
  times; where the reviewed contract gives a negative no such instant, the rule returns to
  design. No status and no remembered negative is carried over a restart: a fresh step is
  required, and it is judged by the window alone.
- **A newer ready status whose window has not opened** (D17's lower bound) grants nothing
  yet. The ready status before it still counts, within its own window alone, only where the
  newer one verified and the two are coherent: one connection, payee and mode, and a
  `read_at` no earlier than the held one's. Its window is never extended, and once ended it
  is never trusted again. Where they are not coherent, neither is trusted.

The result is the one answer two readers judge, each applying D17's rule at the moment it
reads and calling nothing over the network:

- **Readiness.** Arkhai payments' preflight reads it through the readiness resources the
  compositions already pass, so payments readiness still contacts no service.
- **Acceptance.** Each composition's acceptance hook reads the same result synchronously.

**The provider's vocabulary is its own.** The payments service distinguishes ready from not
ready, with reasons; the connection service's answer carries the states it maps them to. The
names, and which of them are authenticated negatives, are taken from the provider's reviewed
vectors (D4), and nothing here adds or renames one. A state the vectors do not define is
outside the contract.

The blocker states its kind from its cause, as "Readiness blockers state their kind"
requires; this change adds the kind `authority` there, for a blocker an authority the
mechanism depends on states, under its signature, after it was reached, and which the seller
clears at that authority rather than in the storefront's configuration. Publication rules a
mechanism out on an `authority` blocker as on a `configuration` one, and otherwise treats the
blocker as it treats any mechanism's:

| Cause | Kind | An open listing left with no other option |
|---|---|---|
| An authenticated negative, and any ready status that does not yet outrank it | `authority` | Closes as `no_settlement_option` |
| No `[StorefrontConnection]` section; a document that names another environment; a well-formed signed document no configured directory principal signed; no clock proof source configured, or one that does not apply to the process's time source or is not the qualified one (D17) | `configuration` | Closes as `no_settlement_option` |
| No answer, or a generic error or refusal; a status answer that does not verify, an unsigned gateway error and one signed by a principal the document does not list included; a document that cannot be fetched, is served past its validity, or is no signed document at all; no reviewed operating bound of the provider's for the environment (D17); no step yet since start; a ready status past its window or not yet in it; a clock proof that is stale, disrupted or contradicted; an answer outside the contract | `reachability` | Held on its last-published terms, as during an outage of the Payments service |

`reachability` means readiness could not be determined. Under either kind no new paid
option publishes and no paid deal is accepted; an answer that does not verify is never
read as the seller's authorization or as a signed negative. Only the fate of an open
listing differs, and only a real error of the storefront's own configuration, the
directory trust it states included, closes it.

A listing closed so reopens under the same identity on the first cycle after its cause is
cleared and a ready status is trusted, subject to every publication approval control that
applies to it, a withdrawal epoch among them (D13).

**The operator is told which cause.** The blocker's code is `payout_not_ready` for every
cause. The mechanism's public readiness detail carries, beside it, the cause's own reason,
the action that clears it, and when the last step ran, each cause distinct: an operator can
tell a missing clock proof from a stale one, a disrupted one, evidence that contradicts it,
a missing provider bound, an expired status and an unreachable service. No action tells an
operator to loosen a time check.

So an authenticated negative withdraws the paid option, and an unknown status publishes no
new paid option and holds an open listing as any outage does. A listing that also carries
another option drops its paid option on refresh either way.

**Acceptance is gated.** A held listing still negotiates, so the hold alone would let a buyer
book a paid deal while payout status is unknown. A storefront with a `paid` connection
accepts no deal settling through Arkhai payments unless the probe's last result is a ready
status trusted at that moment; without one it refuses with `payout_not_ready`, which the
buyer may retry. Every other mechanism's acceptance, every deal already accepted and its
servicing, and every storefront without a `paid` connection, are unchanged.

The refusal is a typed one. The negotiation runtime gains a retryable refusal beside
`NegotiationUnavailableError`, which the acceptance hook raises; both storefronts'
controllers answer it 503 with `error` `payout_not_ready`, the deal's mechanism and a hint
that the seller's payouts are not currently confirmed; the negotiation is left open and
unchanged, so the buyer may accept again; and the storefront client classifies it as a
retryable refusal. The accept route records its outcome for exact retry, so an exact retry,
the same request id and body, is answered with the same 503: a retry of a `payout_not_ready`
acceptance is a new acceptance request with a new request id, which is judged afresh, and
the client's classification says so. Every cause is answered alike: the buyer learns only
that paid settlement is not available now, never the seller's payout state or the
storefront's clock state.

- **No marker, or `case = "introductions"`:** no status is read and Arkhai payments
  readiness is judged as before, reading no clock proof, so every manually configured
  storefront is unchanged. A storefront with a proof source configured reads its proof for
  its administrator status alone (D18).
- **A malformed marker** — a missing connection id or an unknown case: the storefront refuses
  to start, as for any invalid configuration.
- **A `paid` marker whose service cannot be resolved:** Arkhai payments is unready with
  `payout_not_ready`, of the kind the table gives its cause.

**The hold, the gate and paid `connect` ship together.** `connect` refuses the case `paid`
before it starts anything until the hold, the acceptance gate and the payout check are all in
the tree and D17's evidence is met, so no tree installs a paid connection whose storefront
does not hold it.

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
- Labelling an authenticated negative `configuration`, its cause being the seller's payouts,
  which no configuration edit clears; or widening `configuration`'s definition to cover it,
  which makes that misnomer official.
- Keeping two kinds and closing a paid-only listing on an authenticated negative by a
  payout-specific publication rule, which puts one mechanism's detail into a classification
  that otherwise reads only kinds.
- Labelling an unverifiable answer or a missing provider bound `configuration`: the
  storefront's configuration causes neither, an unsigned gateway error is also a generic
  error, and either would close listings on a fault that says nothing of the seller.
- A third kind for evidence a dependency cannot supply: it changes the shared contract
  again to reach the listing behaviour `reachability` already has.
- Reading a generic error as an authenticated negative: it closes listings on a fault of the
  service that says nothing of the seller.
- Leaving a still-valid ready status trusted through a failed step: it keeps taking paid work
  while the newest evidence is missing or refused.
- Asking the service from inside the preflight, which calls it once per candidate per
  cycle while payouts are not ready, and leaves the synchronous acceptance hook to block on
  the network or judge another answer than publication did.
- A coalesced, time-bounded read on demand shared by both readers: it needs its own
  concurrency control and retry budget, its refresh follows whatever else asks, and a
  stalled service shows as slow negotiation rather than as a blocker.
- Bounding each call of a step rather than the step: a slow document fetch then spends the
  time the status needs to be renewed in.
- An interval of 15 seconds, which doubles the requests every paid storefront sends.
- Revising the general reachability hold, which changes every mechanism's outage behaviour.
- A runtime descriptor the CLI copies into the overlay — the service origin and trusted
  principals beside the marker: a second copy of the document's trust material, stale
  without warning when the service rotates its principals or moves, curable only by running
  `connect` again.
- Refusing a paid acceptance through the existing `NegotiationUnavailableError`: the buyer
  is told `listing_source_unavailable`, the wrong cause, and cannot tell it from a listing
  to abandon.
- Declaring the accept route's 503 outcomes unrecorded, so an exact retry is judged again:
  it weakens, for one refusal, the recorded outcome every recorded route relies on so that a
  lost reply never takes a deal twice.

Decided by the owner, relayed by the coordinator. The marker's case and the storefront's
resolution of the service were settled in the triage of review 04 (F1), by the owner's
answer; the blocker's kind by cause and the acceptance gate in the triage of review 10 (F1),
by the owner's word, relayed by the coordinator; the `authority` kind in the triage of
review 16 (F1), and the probe loop as the one source both readers judge in its F2, each by
the owner's word, relayed by the coordinator. The refusal's wire form (F9) was settled in the
triage of review 23, and a retry being a new acceptance request (F7) in that of review 36,
each by the owner's word, relayed by the coordinator. The schedule and its budget, the end of
trust on a failed step, the states taken from the reviewed vectors, the causes and their
diagnostics, and the paid pieces shipping together replace the clock margin the triages of
reviews 23 (F10) and 36 (F4) settled, on 90 O6, by the owner's word, relayed by the
coordinator. The unverifiable and missing-bound causes as `reachability` (F1), and the
negative's dominance, on the producer's reviewed ordering contract, were settled in the
triage of review 110, each by the owner's word, relayed by the coordinator.

### D7 — The connection service is found from a configured, pinned document

A public `[StorefrontConnection]` section names the seller-services document, the
environment, and the directory principals that sign it, with no packaged default:

```toml
[StorefrontConnection]
service_document     = "https://arkhai.io/.well-known/arkhai/seller-services.json"
environment          = "prod"
directory_principals = [{ scheme = "ed25519", identifier = "3aYk…Lp0" }]
payout_probe_interval_seconds = 30   # between the starts of two payout probe steps (D6)
payout_probe_timeout_seconds  = 10   # one step's whole budget, document and retries included (D6)
```

Both probe settings are read only by a storefront with a `paid` connection. A paid
configuration whose interval plus budget is 60 seconds or more, the longest a payout status
lives (D17), can never renew one in time: `connect` refuses it before starting, and the
storefront refuses to start on it, naming both settings, as for any invalid setting. Evidence
from outside the configuration never does that: a storefront whose clock proof or provider
bound is missing starts, holds new paid work and says why, so its introductions and accepted
deals go on.

There is no clock margin setting: `payout_clock_margin_seconds`, which the branch carries and
no release does, is removed with no number in its place. Where the storefront finds its
host's clock proof is a setting of this section, named once the tool that gives the proof is
qualified (D17); it states where the proof is, never how accurate a clock is.

The CLI accepts the document only when its signature verifies under a configured directory
principal, it is within its validity, and its environment is the configured one; it takes
the service origin, verification URI and service principals from it, and ignores services
it does not know. Nothing is taken from a registry. The running storefront reads the same
section and resolves the service the same way for a `paid` connection's payout status (D6);
the verifier is the client kit's (D11). The payout probe judges the document's end of
validity at the latest instant D17 derives from the process's time reading and the host's
clock proof, so a slow clock never keeps an expired document in use there.

Rejected: refusing to start for want of a clock proof or a provider bound, which stops
introductions and the servicing of accepted deals over evidence the configuration does not
hold.

Follows the buyer's `[Account] issuer`. Decided by the owner, relayed by the coordinator. The
probe settings' meaning, their refusal, and the margin's removal were settled on 90 O6, by
the owner's word, relayed by the coordinator.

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
  provider's ten minutes or a deadline the provider states. Anchored there it can only end
  early, so it takes no clock margin.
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
connection, payout status. The payout check reads the running storefront's own judgement
from its administrator status (D18): it sends no payout request and reads no clock proof of
its own, and `ok` says that storefront, loaded with the files named, trusted a ready status
at the moment of the read. A missing or stale proof is `failed` with its own code, never
`ok`, and so is a status read with no usable URL (`input_not_given`, D18), never `not_run`. The Payments check reads the balance of the payee account
`--account` names, and is `not_run` without it. The Mediation check reads with each
configured Mediation credential on its own, under its full binding. The endpoint check
passes only on a health response stating its status and checks. A configured URL may carry
a credential, so an endpoint result names the input that gave the address and prints no URL,
and a registry is named without its URL's user information, query or fragment; the accepted
configurations are unchanged. Showing a cleaned storefront origin was rejected, the input's
name being enough to find the address. Decided in the triage of implementation review 137
(F1), by the owner's word. These probes are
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
header: a read-only open of a WAL database can create files beside it. The VM storefront's
settlement preflight reads no database, so its `check` is no evidence that a VM storefront
will start, a gap the change index records with no owner. Run bare, `check` writes nothing of its own anywhere, as an operational command run bare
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
acceptance hook. The rule of D17 is one function of the client kit, which both readers and
the status report (D18) call; it takes the host's clock proof through a port the client kit
defines, and the instant from the process's one time source. The port gives evidence and no
time: the bound on the system clock's distance from UTC, when it was observed and until when
it holds, whether the clock was disrupted, the proof's generation, its source's identity and
the time source it applies to (D17). Each composition supplies the qualified tool's reader
behind it. The retryable
`payout_not_ready` refusal (D6) is a type of
`kit/negotiation-runtime`, beside its other refusals, which both storefronts' controllers
map and the storefront client classifies. The atomic replacement's backup path and mode
with no backup, and the guarded removal (D1), are `market_config`'s, and so is the
explicit-layers resolution D12 uses: the storefront's layer files named as paths, with the
secret overlay as one of them or held in memory, and the environment, which both
storefronts' settings sources accept beside their fixed XDG files. Over named files it merges
as the storefront's loader does and differs in one way: it refuses what would have the loader
read something else than the files named (D9). `make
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
candidate overlay, and the environment the CLI runs in. That reading is the storefront's but
for D9's refusals: a storefront that relies on a loader control, on a value naming a file, or
on a hooks file keeps running as it does, and `connect` and `check` refuse its files, naming
what to remove, rather than judge a configuration read partly from files nobody named. On
what it resolves, the CLI refuses, naming the setting, its layer and its form and never its value, when:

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
host's clock proof (D17), the `payout_not_ready` refusal and its answer, the ownership mark and the registry route are all
new against `marketplace-v0.5.0`, so no migration or compatibility path is needed;
only a storefront with a `paid` connection reports an `authority` blocker, and publication's
classification already rules a mechanism out on any blocker that is not `reachability`.
`payout_clock_margin_seconds`, which only this branch carried, is removed with no refusal
naming it. The refusals of what a named-file run would read beside its files (D9) are
`check`'s and `connect`'s alone, both new, so no running storefront's configuration is
refused by them.
The atomic replacement's backup path and mode with no backup are new parameters whose
defaults keep the settlement migration's calls as they are. A storefront configured without
a connection reads its configuration as before. A registry older than D3's route leaves registry keys `installed`
(D3). A storefront older than this change ignores `[StorefrontConnection]` and its marker,
so it reports no connection, which keeps `connect verify` from acknowledging `verified`,
and reports no clock proof in its status, so a `paid` connect against it is refused before
the start (D18). An `introductions` connect asks it for no proof.

That refusal covers connecting alone. A release without the hold, rolled back to over an
installed `paid` connection, would sell on the connection's key with no hold, so such a
rollback passes the gate the Migration Plan states or does not happen.

Decided by the owner, relayed by the coordinator. The rollback gate was settled in the
triage of review 121 (F2), by the owner's word, relayed by the coordinator.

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
  in memory, matching what the storefront's own loader reads from its fixed files, and
  refusing each loader control, each value naming a file and a hooks file beside a named one,
  naming it, while the storefront's own loading is unchanged, the
  definitive-failure table (a registry 401 and 403 definitive; a Payments 500, 429 and
  wrong-account 403 unknown), the payout blocker's kind and reason for each cause, an
  `authority` blocker ruling its mechanism out, and D17's rule over a clock-proof double
  and an injected time source: the reading taken once per judgement; a proof observed within
  the second the reading stands for accepted, one observed at the next second or later
  refused; one ending within that second; a source identity or
  generation that changes between the checks around the reading; a proof for another time
  source than the process's, and an unqualified one;
  each bound just inside, at and just past `read_at` and `valid_until`, equality at the end
  expired; whole-second readings rounded against trust; an uncertainty and a provider bound
  each moving both ends; a proof absent, past its currency or disrupted; a generation that
  changed between two reads with nothing read in between, and a routine refresh that keeps
  it; `read_at` after the latest instant plus the bound told apart from a window not yet
  open; a ready status within twice the bound of a negative and one beyond it; an unsigned
  gateway error held rather than closing; a status dated in the future, one living longer than the contract
  allows, and one with no `read_at`; and a schedule whose interval and budget reach 60
  seconds refused, naming both.
- **Integration:** the registry route on SQLite and PostgreSQL, in both write-key modes,
  for a write-scoped, unknown, read-scoped and revoked key and a missing bearer; the payout
  blocker read from the `payout-status-probe` loop, for a `paid` marker, an `introductions`
  marker, no marker, and an unresolvable service document; in both storefronts, with an
  injected clock and clock proof and explicit steps, the transitions from an authenticated
  negative to ready, ready to expired (read as `reachability`, the loops held or not), ready
  to a failed step, whether a missed answer, a generic error, or an answer that does not
  verify, each ending trust at once, a clock step and a stale proof ending it between two
  steps, a slow answer that arrives in or past its window, a newer ready status whose window
  has not opened beside a coherent and an incoherent held one, the document unreachable while
  the status route answers and the reverse, and recovery only on a step that reads fresh
  evidence under a current proof, a proof restored alone granting nothing, the preflight
  calling no service; a proof lost and restored between two reads, and one across a restart;
  the status report under the administrator role and absent for a `service` reader; a
  missing proof and a missing provider bound each leaving the
  storefront started, its introductions publishing and an accepted deal serviced;
  a published paid-only listing that closes when its status turns to an authenticated
  negative and is held when the service stops answering; and, during that hold, a paid acceptance refused
  with `payout_not_ready` and, after a step reads a fresh `ready`, an exact retry of that
  acceptance answered the same recorded 503 while a new acceptance request is accepted;
  both storefronts' controllers answering that refusal 503 `payout_not_ready` with the
  negotiation left open, for an authenticated negative and every unknown cause alike, and the
  storefront client classifying it as retryable by a new request.
- **Helm validation:** a chart release's storefront, its secret overlay mounted from its
  Secret, reporting the installed connection in its status; and the documented one-off run
  rewriting the exported overlay, which, loaded back into the Secret, the restarted
  storefront reports. Settled in the triage of review 151 (F1).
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
  a `paid` connect refused before the start while its gates or evidence are not in place, and
  with a schedule that can renew nothing, a `check` whose payout proof is missing,
  and `disconnect --connection <id> --apply`; and, with the CLI and the storefront on
  different hosts, a `paid` connect and `check` judged by the storefront's proof alone: a proof on the CLI's host only, on the storefront's only, a first `paid` connect that
  succeeds with no prior connection and one from an `introductions` marker, each with only
  the proof setting and the service origins configured and no issued key; a storefront with
  no provider bound or another value than the CLI's; a templated `base_url` with and without
  `--storefront-url` for `connect`, `check` and `connect verify`, nothing sent or started
  without it and the phase unchanged; no administrator identity, a
  storefront reporting no proof, another principal at the URL, another or a previous
  connection loaded, an input or an installed value differing from the files named, and
  `connect verify` acknowledging `verified` while payouts are held.

**The rollback gate is proven in each domain**, VM and bare metal, across two exact sides,
before any document offers a rollback with installed paid credentials: the build this change
ships, from its validated commit with the image's digest recorded, and the existing published
release rolled back to, run from its published artifacts. It creates no release. On both
sides it proves:

- the effective `[Settlement.arkhai_payments].enabled` under every configuration layer and
  deployment override: the configuration files the deployment names, the secret overlay, and
  the `STOREFRONT_` environment variables a chart sets;
- startup with another mechanism enabled, and the refusal to start with none;
- paid terms withdrawn, both in the storefront's store and at every registry, for listings
  priced by Arkhai payments clauses from every tier that applies in the domain (configured
  defaults, per-model defaults, pool hints and storefront pool overrides), where Arkhai
  payments is the listing's only mechanism and where it is one of several;
- a clause or other input that cannot be read, which leaves a listing as it was, failing the
  withdrawal check and so blocking the rollback;
- where the release has an operator approval mode, paid terms withdrawn in that mode too,
  none kept while an approval is pending;
- a fresh acceptance and one of a negotiation already in flight both refused; and
- a deal accepted before the rollback serviced to its end by the older release.

**The final tree of each round is validated whole**: the pipeline, local and Helm evidence;
strict OpenSpec validation; every repository check, run with the installed workflow's own
interpreter where its launcher fails. The Helm evidence holds the chart proof above once
section 8c adds it. Record 94
validated an earlier tree than the branch's, so the first round after this design validates
everything since, that round's fixes included.

No live provider, account, registry or credential operation, and no full VM run while the
integrated Webapp validation uses the VM.

Decided by the owner, relayed by the coordinator.

### D16 — Implementation cadence

Four rounds, each reviewed before the next. Round 1 is implemented.

1. **Round 1, two sessions, coupled to nothing of the provider's.** First, the registry
   write-key check route (D3) and the status field (D2). Second, the install, backup and
   resume machinery (D1, D8, D12), the VM Compose stack's secret overlay mount (since
   retired) with its `.example`, and `check` (D9), read-only when run bare.
2. **Round 2, one session, coupled to nothing of the provider's.** The clock margin setting is
   removed from the section's model, both charts' values schemas and their tests, and the
   probe settings take D7's meaning and refusal.
3. **Round 3, two sessions, once the provider's reviewed vectors are published (D4).** The
   introductions half: first, the client kit, discovery, and `connect` refusing the case
   `paid`; second, `verify` with its administrator-signed status read, replace, the definitive
   failure after `installed` as D2's table defines it, `disconnect` with its named target and
   preview, in both CLIs (D2, D7, D10, D11), the `check --report` report, and the documents,
   among them where the CLI runs in each deployment.
4. **Round 4, two sessions, the paid half.**
   - The first qualifies the host's clock proof on a local
     Kubernetes cluster (D17). It starts on this design's review and the plan's alone, needs
     nothing of round 3 or of the provider, and may run before round 3. It writes no code that
     depends on a proof, and its findings are reviewed.
   - The second starts only once those findings and the provider's evidence D17 lists are
     reviewed, and the signed `payments` entry is published (D5). It delivers together paid
     `connect`, the publication hold — the `authority` kind, the `payout-status-probe` loop,
     both its readers — the typed `payout_not_ready` refusal in the runtime, both controllers
     and the storefront client, the storefront's status report and the CLI's reading of it (D18),
     the payout check, the rollback gate's proof (D15), and the paid seller's documents.

The paid half stays in this change. The split returns to the owner, as a decision of
theirs, only if round 3 has validated while evidence the paid half depends on (D17's list,
the host clock proof's qualification included, and the signed `payments` entry) is still
absent. Splitting now would close nothing sooner, since round 3 waits on the provider's
vectors too. Decided in the triage of review 110 (F6), by the owner's word, relayed by the
coordinator.

So the qualification waits on nothing that waits on it, and no round leaves a tree in which a
paid connection can be installed without its gates.

Rejected: one remaining round, in which introductions wait for clock evidence they do not
use.

Decided by the owner, relayed by the coordinator.

### D17 — A payout status is trusted only inside its window, under proven clock bounds

The payments service signs a payout status with `read_at`, taken on its own clock before its
first read, and `valid_until`, 60 seconds later. It holds while `read_at <= now <
valid_until`, with no leeway and no extension. The connection service verifies that status —
its signature, payee and mode — under its own pinned provider and on its own clock, and
answers a storefront with a `valid_until` never later than the one it verified. The
storefront is the party whose safety rests on that window, on clocks that are not its own
(`adversarial-design.md`, "Where two clocks must agree, the party that depends on it covers
the difference"), so it trusts a status only on evidence of how far the clocks can differ:

- **The host's clock proof** is evidence about one clock, the system clock that the
  storefront's wall time source reads. It gives no time. It states how far that clock can be
  from UTC, *U*, drift over its validity included; when it was observed and until when it
  holds; whether the clock was disrupted; its generation; its source's identity; and which
  time source it applies to.
- **The provider's operating bound**, *P*, covers the two instants a status signs. The
  payments service fixes `read_at` and `valid_until` conservatively against UTC at its
  observation, before its first read, and each stands within *P* of UTC as of that
  observation. Nothing relies on how the issuer's clock runs afterwards. The provider
  publishes *P* with its reviewed contract, for each environment: its value, how it is
  enforced and monitored, and that no status is signed while it cannot be met.

*P* is never widened within a compatible contract. A wider bound needs an incompatible
version whose statuses no storefront or relay of the earlier one accepts, and SCM relies on
that only on reviewed evidence that incompatible versions fail closed. Without that
guarantee on the reviewed wire, widening is not permitted until a separately reviewed
incompatible upgrade. SCM assumes no value and edits no contract of the provider's.

Every instant of the judgement comes from the process's one time source
(`implementation.md`, "One time source per process"; `injected-time`). Each reader, at each
read, reads the proof, reads the source once, as `t`, and then reads the proof's source
identity and generation again; a change in either, an observed clock step among them,
grants nothing. The source reads whole seconds, so `t` stands for every instant from `t` up
to, not including, `t + 1`, and the proof must apply to that whole interval: observed before
`t + 1`, and holding beyond `t + 1`. The proof is read before the source, so a genuine
observation precedes `t + 1`, one within the current second included. The proof states both
instants as readings of the clock it is about, so neither comparison crosses clocks. Within
the interval:

```text
earliest = t - U                  latest = t + 1 + U

earliest - P >= read_at           not before every clock within the bounds has reached it
latest   + P <  valid_until       and never once one of them could have; equality is expired
```

The observation instant and the proof's end are compared with `t` only as a consistency
guard on the proof; neither judges a status, and the status window's two tests are unaffected
by when within the second the proof was observed. Nothing is clamped, extended, or allowed a
leeway, and no value stands in for a missing one.

With invented figures, a status read at 12:00:00 and valid until 12:01:00, *U* of 0.2 and
*P* of 0.5: at a reading of 12:00:00 it is not yet trusted, since 11:59:59.8 less 0.5 is
before `read_at`; at 12:00:01 and at 12:00:58 it is, 12:00:59.7 being before the end; at
12:00:59 it has expired.

**Real and injected time are never mixed.** A proof applies only to the time source it was
made about, and the host's tool observes the system clock, so under injected time no proof a
production setting can name applies. A test composes its own evidence for its injected
source through the port; no setting selects test evidence. A proof that does not apply to
the process's source, or comes from a source that is not the qualified one, grants no paid
trust, as a `configuration` cause with a reason of its own. It refuses no startup and no
time source: introductions publish and accepted deals are serviced.

**Freshness is strict.** The host's proof is read at the moment of each judgement, and one
past the instant it holds until is no proof. A disruption can come and go between two
reads, so the proof also carries a generation: the qualified source, or the observer
qualified with it, changes it across every lapse, disruption and restart, never repeating
one, and keeps it across a routine refresh of unbroken validity. A probe step records the
source identity and generation when it begins, keeps its answer only if both are unchanged,
and every later judgement compares them again. A status read under another generation is not
trusted until a fresh step reads one. SCM does not approximate the generation by polling the
proof.

**A status can contradict the bounds, never establish them.** A `read_at` later than the
latest instant plus *P* is possible under no true time: trust ends in that status and in
any earlier one, until a later step reads a fresh one under current evidence. It is apart
from a window not yet open, `read_at` after the earliest instant less *P* but no later than
the latest plus *P*, which grants nothing and ends nothing. No signing time enters either
test: the connection service's clock has no stated bound. Every answer's signature,
freshness and expiry checks are unchanged.

**What each party is relied on for.** The payments service, to keep each signed instant
within *P*, to sign none it cannot, and never to widen *P* within a compatible contract.
The connection service, to verify what it relays with a clock proof of its own and to
refuse where it has none; its reviewed publication shows how, and SCM needs no number from
it. Any wait of its own counts against the probe's budget; SCM adds none. The host's
operator, to run a clock proof whose time source is checked against independent evidence, a
healthy time daemon alone being none. If one of them lies or steps outside its bound
unseen, the storefront can take new paid work on a status that has just ended, for at most
the rest of what it believes the window to be.

**The evidence is a prerequisite, and none of it is met.** Dependent work (D16) waits for:

1. the provider's reviewed vectors, showing the connection service's payout answer carries
   `read_at` and `valid_until`; the answer's signing time never stands in for `read_at`;
2. the payments service's reviewed operating bound, as above: what it covers, and that
   incompatible versions fail closed before any widening;
3. the producer's reviewed ordering contract for a ready and a negative status (D6);
4. the connection service's reviewed account of its own verification and clock proof; and
5. a clock proof tool qualified on a local Kubernetes cluster.

The first four are published beside the wire contract and vendored with it (D4); none adds
a wire field of SCM's asking, and a change of the bound is a new reviewed publication. A
contract that cannot give one of them returns this decision to design.

**Qualifying the host's proof.** The qualification depends on none of the provider's evidence
and precedes every line of code that reads a proof. It shows, for one named source version of an
existing tool, read from the storefront's own container under Kubernetes: that
its bound is about the system clock the storefront's process reads there, and covers
uncertainty and drift; that its identity and generation can be read on both sides of a
reading of that clock; that it states its own currency; that a clock step, a
stopped daemon, a suspended host and a restarted one each read as no proof; that the
generation changes for each of these, for a disruption and recovery no ordinary reader saw
and for a restart of the observer, and not for a routine refresh; when and how often the
tool observes, and the instants it states, on which clock; what independent
evidence its time source is held to; what the host must run and the container must mount; and
what it does on a host lacking what it needs. Its findings are recorded in this design and
reviewed before the paid work is planned further. The record names the exact environment,
the tool's source version, each experiment and what was observed, so that another operator
of the tool can rest on it without repeating them: the connection service's reviewed account
(item 4) may cite it, and must still show for itself that its conditions are equivalent. The chart is the only operator deployment, so no
second environment is qualified (settled in the triage of review 151, F2, by the owner's
word). Where no tool qualifies, the
decision returns to design; none is written here in its place without that.

A paid seller's storefront host must therefore supply a current clock proof, which the seller documents
state as a requirement of a paid connection, and of nothing else.

**What the bounds leave.** Renewing without a gap needs the interval, the step's budget, the
status's age when read, and four times the two uncertainties together to fit in the 60
seconds. With the defaults that leaves 20 seconds for the age, four times the sum of *P* and the
host's uncertainty, and at most two seconds lost to the whole-second reading. This is arithmetic on the schedule, not evidence of any clock; bounds too
wide for it pause new paid work between steps and never widen the window.

Rejected:

- **A configured margin**, 60 seconds or any smaller number: 60 leaves no usable time on
  perfect clocks, and any number is a guess that accepts expired evidence once the clocks
  differ by more.
- **Measuring the service's clock from each signed round trip**, with a rate taken from the
  last two answers: a past rate bounds no future one, a step between two probes leaves an
  expired status trusted, and it says nothing of the provider's clock.
- **The host's time daemon or the kernel's error estimate alone**, which are right only while
  their source is and are not documented to mark every step; each may serve as a cross-check.
- **A clock bound signed into each status**, a change to the provider's wire where a reviewed
  bound outside it suffices.
- **Leaving the last decision to the payments service**, refusing approval to a payee whose
  payouts are not ready: it may stand behind both gates and replaces neither, since the deal
  is accepted first.
- **A connection-service clock bound and a signing-time comparison**, a number no evidence
  item supplies, for a check the signed `read_at` already makes without it.
- **Trusting a status under any currently valid proof**, which lets one survive a lapse.
- **A proof that gives the true time's earliest and latest instants**, a second business
  clock beside the process's source, which under injected time mixes real and injected
  instants in one judgement; cross-checking it against the source still leaves it deciding
  the window; and an exception to the one-source rule would contradict `injected-time`.
- **Polling the proof to count its changes**, which misses what falls between two polls.
- **Carrying *P* in the signed seller-services document**, a provider field signed by the
  directory rather than by the service whose promise it is; or **accepting a stale vendored
  bound** as a risk.
- **Moving paid connection to a change of its own**, which changes this change's scope.

Decided by the owner, relayed by the coordinator: that clock accuracy is verified before a
paid rental is accepted, by the owner's own answer; the operating bounds and the host's
proof, both ends of the window, the strict freshness, `read_at` with no stand-in, and the
qualification before dependent work, by the owner's word on the coordinator's decisions. The
bound over the two signed endpoints and its never widening (F5), the contradiction test
without the signing time (F4) and the proof generation (F3) were settled in the triage of
review 110, each by the owner's word, relayed by the coordinator. The proof as evidence
about the one time source, its interval and its binding to that source, replacing a proof
that gave instants, was settled in the triage of review 121, by the owner's word, relayed by
the coordinator, and the observation within the current second in the triage of review 129
(F2), likewise.

#### Qualification of the host's clock proof

No tool qualified. Neither ClockBound 2.0.3 nor ClockBound 3.0.0 gives the proof this
decision needs, so the decision returns to design. This record names no substitute.

The connection service may cite this record, and must still show for itself that its own
conditions are equivalent to those below.

**Environment.** One disposable x86_64 KVM guest (QEMU 8.2.10, q35, 6 vCPUs, 12 GiB,
virtio devices, user-mode networking, `kvm-clock`, no display or passthrough device, no
VMClock device, S3 enabled), removed with its disk afterwards. Guest: Ubuntu 24.04.5 from
the dated cloud image 20261017, kernel 6.8.0-147-generic, systemd 255, Docker 29.1.3,
kind 0.33.0 with node image
`kindest/node:v1.37.0@sha256:a1ed56cfb0e7b93589bdf97c8cd566405a265939e3620fc4f5de89adff580ae5`
(Kubernetes 1.37.0, containerd 2.3.4), chrony 4.5-1ubuntu4.2.

**The container that read.** A pod of the VM storefront image built from source commit
`b9c564cdc0f6a11f9e16f822594a53b259bc80a6` (`make dist-release-set`, `make build-storefront`),
image id `sha256:485cccb3b84ef8b51de72b563bf0226ac042e44c71b71f79b2d5c8bd07625f71`. It ran as
uid 1000 with a read-only root filesystem, every capability dropped and no privilege
escalation, and mounted the guest's `/run/clockbound` read-only through the kind node at
`/var/run/clockbound`. The guest's system clock is the clock its processes read.

**Tools and configuration.**

- **ClockBound 2.0.3**, crates `clock-bound-d` (SHA-256
  `57d1b180cf45b60779c85fe5768cde1c399f286721103269268492af6e523f88`) and
  `clock-bound-client`, built with `cargo install --locked` under rustc 1.101.0. The daemon
  ran as chrony's user under a systemd unit with `RuntimeDirectory=clockbound` preserved
  across restarts, as `--max-drift-rate 50 --disable-clock-disruption-support`. chrony kept
  the distribution's pool sources and `makestep 1 3`, with `maxclockerror 50` added.
- **ClockBound 3.0.0**, tag commit `281c8dd5be89c2e2992c63b599e1e8a2e6f2a2b8`, built the same
  way with the `daemon` feature. The daemon ran as root with no configuration file, and no
  other time daemon ran.

**Readers, in the container.** A program calling each version's `ClockBoundClient::now()`
every 250 ms; a Python dump of the shared-memory segment's documented fields beside
`CLOCK_REALTIME`, `CLOCK_MONOTONIC`, `CLOCK_MONOTONIC_COARSE` and `CLOCK_BOOTTIME` every
250 ms; and, for 2.0.3's steps, a Python loop reading the segment every millisecond. A
reading counted as a proof only where the status was `Synchronized`, the most favourable
rule a reader could apply.

**Experiments**, each run in the guest from a settled proof unless the observation says
otherwise:

| Experiment | Command |
|---|---|
| Routine refresh | none for 20 s |
| Step forward, step back | `date -s '+100 sec'`, `date -s '-100 sec'` |
| A disruption and recovery no ordinary reader saw | the two steps run back to back |
| Observer stopped, and restarted | `systemctl stop` then `start` of the ClockBound unit |
| Step while the observer is stopped | `systemctl stop`, then `date -s '+100 sec'` |
| Time daemon stopped (2.0.3) | `systemctl stop chrony` |
| Time sources unreachable (3.0.0) | `iptables` dropping outbound UDP port 123 |
| Host suspended | `echo mem > /sys/power/state`, woken after about 70 s by the QEMU monitor's `system_wakeup` |
| Host paused without its knowledge | the QEMU monitor's `stop`, then `cont` after 60 s |
| Host restarted | `systemctl reboot` |
| Missing prerequisites | the segment removed; 2.0.3 started without chrony, and without `--disable-clock-disruption-support`; 3.0.0 started as `nobody` |

**ClockBound 2.0.3: unqualified.** Its bound is chrony's
`root_delay / 2 + root_dispersion + |current_correction|`, read every 100 ms and grown at
the configured drift rate, about `CLOCK_REALTIME`.

| Item | Result | Observation |
|---|---|---|
| The bound is about the system clock and covers uncertainty and drift while it holds | failed | After the pause it read `Synchronized` within ±84 ms while the clock was 61.6 s behind |
| Source identity and generation readable around a reading | failed | The segment names no source. Its `generation` is a write sequence counter; `disruption_marker` is the only other such field |
| States when it observed and until when it holds, on which clock, and how often | failed | `as_of` and `void_after` (`as_of` + 1000 s) are monotonic-clock readings, which do not advance in suspend, not readings of the system clock. `as_of` is when chrony was asked, every 100 ms, not when chrony measured; chrony polled its sources every 64 s when read |
| Step forward reads as no proof | failed | In two runs the first read after the step was `Synchronized` with the old bound; `FreeRunning` followed 26 and 49 ms after the step |
| Step back reads as no proof | failed | As forward, `FreeRunning` following after 13 ms. The status then stays `FreeRunning`, with the old bound, until chrony synchronizes again |
| Stopped observer reads as no proof | failed | The client read `Synchronized` for 5 s after the stop, on a clock 100 s wrong when stepped in that time, then `FreeRunning`. The segment itself kept `Synchronized` |
| Stopped time daemon reads as no proof | made | `FreeRunning` at once, `Unknown` after 5 s; a step in that state stayed `Unknown` |
| Suspended host reads as no proof | failed | The first client read after resume was `Synchronized` with the bound from before the 72 s suspend; `FreeRunning` 250 ms later |
| Paused host reads as no proof | failed | `Synchronized` with bounds of 38 to 84 ms for more than 5 minutes after the guest resumed, on a clock 61.6 s behind, chrony still reporting a normal leap status when asked about 3 minutes in. Then `FreeRunning` and `Unknown`, and once more `Synchronized` for 6 s, its bound by then about ±57 s |
| Restarted host reads as no proof | made | No segment, then `Unknown` until synchronized; one restart began 61 s behind and read `Unknown` until chrony stepped the clock |
| Generation changes across each disruption and never repeats | failed | Across steps, a time daemon stop, suspend, pause and the unseen step and back, nothing changed but what routine writes change, and `disruption_marker` stayed 0. It continued across an observer restart, and after a host restart began again near 0 |
| Generation unchanged across a routine refresh | failed | It changes with every write: 81 distinct values sampled in 20 s |
| Independent evidence for the time source | made | None. The source is whatever chrony is configured with, here unauthenticated public NTP pools; the segment carries nothing of it |
| What the host runs and the container mounts | made | chrony and `clockbound` under chrony's user; on a host without VMClock, the disabling flag. The container mounts the segment's directory read-only and needs no privilege |
| A host lacking what it needs | made | Without chrony the status is `Unknown`. Without VMClock and without the flag the daemon panics at start. With no segment the client fails to open. A client already holding a mapping goes on reading a removed segment |

**ClockBound 3.0.0: unqualified.** It disciplines the system clock itself and publishes a
time of its own computed from the CPU counter, with its bound.

| Item | Result | Observation |
|---|---|---|
| The bound is about the system clock and covers uncertainty and drift while it holds | failed | The client's window is about ClockBound's estimate, not the system clock: after a step it stayed about true time, excluding the system clock by 100 s, and after the pause by 61.8 s |
| Source identity and generation readable around a reading | failed | The segment names no source; `generation` is a write sequence counter |
| States when it observed and until when it holds, on which clock, and how often | failed | `as_of` is ClockBound's own time at a counter value and `void_after` 1000 s later. A segment was written for each accepted sample, several seconds apart after a start; in one run none was written for about 9 minutes after an observer restart, cause not determined |
| Step forward reads as no proof | unproven | The client read `FreeRunning`, as it already did before the step, and the segment kept `Synchronized` |
| Step back reads as no proof | failed | `Synchronized` 30 s after the step, its window excluding the system clock by 100 s |
| Stopped observer reads as no proof | failed | `Synchronized` 30 s after the stop, and on a clock stepped 100 s while it was stopped |
| Unreachable time sources read as no proof | unproven | `FreeRunning` with a growing bound, which it also read between samples before the block |
| Suspended host reads as no proof | failed | `Synchronized` after resume with a window about 600 s from the system clock and moving away. The daemon rejected every later sample as old and did not recover until restarted |
| Paused host reads as no proof | unproven | `FreeRunning` before and after; the segment kept `Synchronized` |
| Restarted host reads as no proof | made | No segment, then `Unknown` until synchronized |
| Generation changes across each disruption and never repeats | failed | Unchanged by a step, a stop, suspend, pause and the unseen step and back; continued across an observer restart in the `shm1` segment the client read, though the `shm0` segment written for older clients began again; began again at 0 after a host restart |
| Generation unchanged across a routine refresh | failed | It changes with every segment written |
| Independent evidence for the time source | made | None. By default, outside its vendor's cloud, unauthenticated public NTP |
| What the host runs and the container mounts | made | `clockbound` as root, with no other time daemon. The container mounts the segment's directory read-only and needs no privilege |
| A host lacking what it needs | made | Unprivileged, the daemon panics at start. Before it reaches a source the status is `Unknown`. It needs no VMClock |

**What ClockBound's documentation states**
([protocol, at tag 3.0.0](https://github.com/aws/clock-bound/blob/281c8dd5be89c2e2992c63b599e1e8a2e6f2a2b8/docs/protocol.md),
which also describes 2.0.3's layout; the
[2.0.3 daemon's README](https://crates.io/crates/clock-bound-d/2.0.3)). For 2.0.3: a bound
on `CLOCK_REALTIME` as of `as_of`, `as_of` and `void_after` on `CLOCK_MONOTONIC_COARSE`, a
`generation` counting segment writes, a `disruption_marker` read from VMClock, and that
`chronyd` must run. For 3.0.0: a bound on the daemon's `as_of` time, carried forward by the
CPU counter, the same counter and marker, and no need of `chronyd`. Neither names a source,
or says what a clock step, a suspend or a pause does to a published bound; those were run.

**Tools left out**, each on its documentation:

- **chrony 4.5 alone** states a bound, `|system_time_offset| + root_dispersion + (0.5 *
  root_delay)`, assuming its source is correct
  ([`chronyc`, "tracking"](https://gitlab.com/chrony/chrony/-/raw/4.5/doc/chronyc.adoc)). It
  is a time daemon's estimate, which alone does not qualify, and it is what 2.0.3 publishes.
  The kernel's `adjtimex` error estimate, and any other time daemon read alone, are left
  out for the same reason.
- **Meta's `fbclock`** (`facebook/time` at `fc3696acc7e5`) bounds the time of a network
  card's PTP hardware clock, which neither this guest nor a seller host is required to have
  ([its README](https://github.com/facebook/time/blob/fc3696acc7e5/fbclock/README.md)).
- **Roughtime** clients (`cloudflare/roughtime` at `aaa1574b4fb5`) measure time from a
  server; they publish no proof about the host's system clock
  ([its README](https://github.com/cloudflare/roughtime/blob/aaa1574b4fb5/README.md)).
- **VMClock alone** is a hypervisor's report of disruptions to a guest's clock, absent on
  this hypervisor
  ([`vmclock-abi.h`](https://github.com/torvalds/linux/blob/v6.13/include/uapi/linux/vmclock-abi.h)).

**What the findings bear on**, each left to this decision: which tool gives the proof; the
setting that names it; what the charts mount; and what supplies the generation, which
neither tool does.

### D18 — The running storefront judges its clock proof; the CLI reads its status

The host that sells is the storefront's, which for a chart seller is not the CLI's. So the
proof is judged there alone, and the CLI reads the answer from the storefront's signed
system status, under the administrator identity D2's `verify` already uses.

A storefront with a proof source configured reports, to the administrator role only and
with or without a connection: its proof's state, current, stale, disrupted, missing or
inapplicable to its time source, judged at the read; its configured environment, service
document and Payments origin; and whether its own vendored provider contract holds an
operating bound for that environment, with the value. For a `paid` connection it adds the
payout judgement by D17's rule at the read, with its cause, the connection id and the payee
the held status names. No key, credential or digest is in it. A `service`-role reader,
`/health` and a buyer see none of it. Judging it reads the held probe result, the proof and
the time source: no record, network call or write is added, and no new role or authority.

Only a build that enforces both the publication hold and the acceptance gate sends the
report, so its presence says the storefront holds both (D6's "ship together").

- **Where it is read.** Every status read, paid `connect`'s, `check`'s payout and `connect
  verify`'s, goes to `--storefront-url`, else `base_url`, and accepts only an answer the
  configured `[Identity.principal]` signed for that request. A `base_url` whose
  `{ZEROTIER_IP}` template is unfilled, with no `--storefront-url`, is no usable URL: nothing
  is sent and no program is started. `connect` refuses before the start; `check` reports
  `payout` `failed` `input_not_given`; `verify` refuses before contacting anything,
  acknowledges nothing and keeps its phase. Each names `--storefront-url`.
- **Paid `connect`** reads it before starting. It refuses unless the proof is current, the
  reported environment, service document and Payments origin are those of `--config`, and
  both the storefront and the CLI hold an operating bound for the environment, of one value.
  No administrator identity, no answer, another principal, no proof source and a storefront
  reporting no proof each refuse it. A first paid connection, from no marker or from
  `introductions`, needs only the proof source and the service origins configured, and no
  key a connection issues.
- **`check`'s `payout`** is `ok` only when the status names the connection the marker in
  `--secrets-file` names, every value the marker owns still matches its digest there, the
  reported inputs are those of the files named, the payee is `--account` where given, and
  the storefront judges a ready status trusted. Anything else is `failed` with its code,
  before the restart that loads the connection included.
- **`connect verify`** depends on the loaded connection and the credential checks, never on
  payout readiness, so a held storefront's keys are still verified.

The CLI's host needs no proof tool, and the proof source is no path the CLI reads (D1). The
storefront must be running, with its proof source configured and mounted, an administrator
named in its configuration and its URL reachable from the CLI before a `paid` connect; the
VM and bare-metal seller quickstarts state these. Nothing the connection issues is needed
to start a storefront or read its status.

One limit is kept: two deployments under one principal with identical inputs, an old host
still answering at the URL say, cannot be told apart, and before connecting there is no
connection id to tell them by. The early answer only avoids a wasted approval; the
storefront that sells applies its own gates whatever the CLI was told.

Rejected:

- **Judging the proof where the CLI runs**, which tests the wrong host for a chart seller.
- **Leaving the first proof judgement to `connect verify`**: a seller replacing a working
  manual paid setup would learn of a missing proof only after paid sales had stopped.
- **Dropping the early refusal**, for the same reason; and **running the CLI in the
  cluster**, against D1's run over the seller's own files.

Decided in the triage of review 110 (F2), by the owner's word, relayed by the coordinator.
The report before a connection, with the storefront's bound (F1), and the rule for a status
read with no usable URL (F3) were settled in the triage of review 121, each by the owner's
word, relayed by the coordinator.

## Questions a design answers

| Decision | Authority | Others hold | If it lies or stops |
|---|---|---|---|
| Whether the storefront connects | The seller, approving in the signed-in web app | The CLI shows the code to compare | Denial or expiry installs nothing |
| Which keys are valid | Their issuer: the registry, the payments service | The overlay holds a copy | A key that fails its check is never acknowledged `verified` |
| Where a key may be used | The signed seller-services document | The local configuration names an origin | A configured origin other than the signed one is refused (D5) |
| Payout readiness | The payments service, through the connection service's signed answer | The storefront's `payout-status-probe` result, read by its blocker and its acceptance gate | An authenticated negative withdraws the paid option; an unknown or expired status publishes no new paid option and holds an open listing as any outage does; either way no paid deal is accepted (D6) |
| Whether a payout status is still valid | The payments service, on its own clock, by the window it signed | The storefront's reading of its host's clock proof and the provider's published operating bound | Without current evidence of both the status is not trusted; a bound broken unseen can admit new paid work on a status that has just ended (D17) |
| Whether this host's clock proof is current | The running storefront, reading its own proof (D18) | The CLI reads the storefront's signed status | Paid `connect` refuses and `check` fails; the storefront's own gates decide whatever the CLI was told |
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
  booking (D6). One lost answer pauses new paid work the same way until the next good step,
  about an interval later.
- A `paid` connect needs a running storefront with an administrator named (D18), and two
  deployments with one principal and identical inputs cannot be told apart.
- A storefront with an installed paid connection may be unable to roll back: one with no
  other valid mechanism enabled cannot, since it does not start with Arkhai payments off,
  and any other is blocked where the gate of the Migration Plan fails or is unproven.
- A restart forgets a remembered negative status (D6), so the first status read after it
  is judged by its window alone.
- A self-hosted seller needs a clock proof on the host to sell for payment through a
  connection (D17), a setup step beside the connection itself; one without it sells by
  introduction, or through a manual paid configuration, as before.
- The paid half waits on evidence other parties publish, with no date, and the change does not
  close until it is delivered.
- A seller who never runs `connect verify` stays `installed`; a replacement then never
  retires its predecessor, whose keys keep working.
- A dedicated write key can be used by any signer that holds it until
  `bind-registry-write-keys-to-principals` lands.
- A paid connection waits on the provider's signed `payments` entry (D5), and every
  connection waits on a registry being issuable at the provider.

## Migration Plan

No data or wire migration: every form is new (D14). Rollback is the previous release, which
ignores `[StorefrontConnection]`, serves no write-key check, and keeps using whatever keys
the overlay holds. A storefront with no installed `paid` connection rolls back as it is.

A release without the hold would sell on an installed `paid` connection's key with no hold,
so a rollback over one is gated. The operator, on the current release:

1. sets `enabled = false` in `[Settlement.arkhai_payments]`, keeping the keys, the
   `[StorefrontConnection]` section and the marker, and does not disconnect while an
   accepted obligation needs them;
2. checks the setting each release will resolve, over every configuration layer and
   deployment override (the named configuration files, the secret overlay and the
   `STOREFRONT_` environment a chart sets), and that another valid
   mechanism is enabled;
3. restarts, and confirms that the paid terms are gone from the storefront's listings and
   from every registry, and that a fresh acceptance and one of a negotiation in flight are
   both refused;
4. rolls back, confirms the same again, and that the older release services the accepted
   paid deals.

No publication clause needs removing. Publication drops a clause that reads in full and names
a disabled mechanism before compiling it, on this code and on `marketplace-v0.5.0`, and bare
metal builds nothing from such a mechanism: a listing with another usable mechanism
republishes without the paid option, and one left with none closes as
`no_settlement_option`. A clause that cannot be read leaves its listing as it was, which
step 3 finds.

The rollback is blocked where no other valid mechanism is enabled: both releases refuse to
start with no enabled settlement mechanism (`storefront-publication`, "A storefront that
cannot publish refuses to start"), so a seller whose only mechanism is Arkhai payments
cannot roll back over an installed paid connection. It is blocked likewise where the actual
withdrawal or acceptance checks of step 3 or 4 fail, an operator approval mode keeping paid
terms included.

The sequence is offered only once D15's proof of it passes in each domain. Where any step
fails or is unproven, the rollback with installed paid credentials is blocked and the
question returns to design. No document tells a seller to enable Arkhai payments again on a
release without the hold. Nothing is rolled back by this change, and no publication rule
changes.

Settled in the triage of review 121 (F2), and its clause, startup and check conditions in the
triage of review 129 (F1), each by the owner's word, relayed by the coordinator.

## Open Questions

- **A Kubernetes Secret writer.** Revisit when chart sellers ask to connect without exporting
  their Secrets' overlay and credential and loading the written overlay back (D1). It stays
  an explicit open question, kept so by the triage of review 23 (F2).
- **Which tool gives the host's clock proof**, the setting that names where it is, and what
  the charts mount for it, and what supplies its generation. Settled on the findings of round 4's
  qualification (D16, D17), before any code that reads a proof is planned.
- **What the provider's wire settles** for the introductions half. Section 4's
  implementation left three points to the published wire: whether every poll is the redeem,
  on which rests installing an answer that arrives in `started` with no window judged before
  its write is recorded; whether the request in flight, kept whole in the state record,
  carries the device code; and whether a replacement may name fewer registries than the
  connection it replaces, or another case, and, where it may, what becomes of the replaced
  connection's values it does not reissue, which its ownership mark would no longer list.
  Revisit when the reviewed vectors are vendored, before any code that consumes them: what the
  wire does not itself answer is decided here, and nothing is assumed meanwhile. Recorded in
  planning from section 4's handoff.
