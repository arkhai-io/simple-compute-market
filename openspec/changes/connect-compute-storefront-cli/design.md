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
  and register thin commands. Both already sign as the storefront principal from
  `[Identity] credential_file` when they publish.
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
  stale original, and refuses a second replacement while its backup exists; the
  settlement migration's "Explicit atomic configuration migration" uses it for a one-time
  change, not a recurring lifecycle.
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
`verified` and, for a replacement, retires the connection it replaces. Discovery is a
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
verify them, and acknowledge; check readiness read-only; replace and disconnect a
connection; hold paid publication on payout readiness for a connected paid storefront; and
keep manual setup and every manually owned value working.

Non-goals:

- The connection service, its approval page and its issuers, which are the Webapp's.
- Registry key issuance, which is `recover-registry-key-issuance`'s, and binding a write key
  to its signer, which is `bind-registry-write-keys-to-principals`'s.
- Approving an offer before its first publication, which is
  `retain-compute-publication-approval`'s; the fee quote, which is
  `consume-payments-fee-quotes-in-scm`'s.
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
```

The CLI refuses a target it cannot write, such as the read-only mount inside a container,
naming it, and refuses to overwrite a value it did not install (D12). It writes through
`market_config`'s atomic replacement with `tomlkit`, at 0600:

- **First install.** A missing overlay is created exclusively, at 0600, with no backup.
- **A backup per operation.** Each install, replacement or disconnect writes its own exact
  backup, `<overlay>.<connection>.bak`, at 0600, and removes it only when that operation
  ends: verified, rolled back, or disconnected. A backup left by another connection's
  operation refuses a new one and is named, so two operations never overlap.
- **Recovery.** Each operation has a state record (D8); `connect --resume` continues it,
  and a failed verification restores its backup.

The recurring lifecycle is built on the helper's atomic replacement and staleness check;
it does not reuse the migration's one-time backup lifecycle.

A chart seller runs the CLI with a local file as `--secrets-file` and loads it into the
existing Secret, a documented step. The running storefront uses the new values after its
next restart.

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

Decided by the owner, relayed by the coordinator. The backup per operation, first creation
and recovery follow the coordinator's evidence that the migration helper refuses a second
replacement while its backup exists.

### D2 — Acknowledgement in two phases: installed in the window, verified once the storefront runs on the keys

1. **Redeem** with the principal's signature and the client key's proof.
2. **Install** the issued values (D1).
3. **Check** each installed credential from the written file (D9).
4. **Acknowledge `installed`** within the 10-minute window, every credential named, never
   `verified`: the running storefront has not yet loaded them.
5. The seller restarts the storefront (or reloads the Secret).
6. **`connect verify`** acknowledges `verified` only when the running storefront's signed
   status reports the connection it loaded, `[StorefrontConnection.installed] connection`,
   and every credential's check passes again.

The storefront's signed system status gains the connection id it loaded, which is no
secret. So a replaced connection's keys are revoked only after the storefront is serving on
their successors. The client key is kept until the `verified` acknowledgement (D8).

Rejected: acknowledging `verified` straight after the local checks, which lets the provider
revoke a replaced connection's keys while the running storefront still uses them.

Decided by the owner, relayed by the coordinator.

### D3 — A registry write key is checked without writing, through a new registry route

The registry serves `POST /api/v1/write-access/check`, admitted as a signed request under
the registry's write rule with the key as its bearer, writing nothing and attributed in the
registry's logs as every judged write is:

```json
{"granted": true, "scope": "write", "key_id": "key_7f3a…"}
```

A key that does not grant a write is refused as a write would be. `check` and
`connect verify` use it to verify a `registry-write` credential. Against a registry that does
not serve the route, the credential is reported `installed`, not `verified`, naming the
registry: a replacement then waits, and the replaced connection's keys keep working.

Rejected:

- Judging the key by the storefront's next write, since a new seller's storefront may write
  nothing.
- A read probe, which proves no write scope.
- Leaving registry keys `installed` forever, under which no replacement would retire its
  predecessor.

The provider leaves checking a registry key without writing to SCM, so the route is this
change's, not split into its own. Decided by the owner, relayed by the coordinator.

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

A storefront whose configuration names an installed `paid` connection gets an Arkhai
payments readiness blocker, `payout_not_ready`. At preflight it asks the connection service
for payout status, signed by its principal; it trusts a `ready` answer until its
`valid_until`, and fails closed on `pending`, `incomplete`, `error`, an expired answer or no
answer. Contact options and every other mechanism keep publishing. A storefront with no
connection is unchanged. This change owns the hold; approving an offer before publication
stays `retain-compute-publication-approval`'s (D13).

Rejected: a hold applied to every storefront, which would stop every manually configured
paid seller, who has no connection to ask.

Decided by the owner, relayed by the coordinator.

### D7 — The connection service is found from a configured, pinned document

A public `[StorefrontConnection]` section names the seller-services document, the
environment, and the directory principals that sign it, with no packaged default:

```toml
[StorefrontConnection]
service_document     = "https://arkhai.io/.well-known/arkhai/seller-services.json"
environment          = "prod"
directory_principals = [{ scheme = "ed25519", identifier = "3aYk…Lp0" }]
```

The CLI accepts the document only when its signature verifies under a configured directory
principal, it is within its validity, and its environment is the configured one; it takes
the service origin, verification URI and service principals from it, and ignores services
it does not know. Nothing is taken from a registry.

Follows the buyer's `[Account] issuer`. Decided by the owner, relayed by the coordinator.

### D8 — Local custody of the client key and the connection's state

The client key is generated exclusively as an owner-only `secret_file.v1` credential beside
the overlay and deleted after the `verified` acknowledgement, or when its connection ends.
Each operation keeps an owner-only JSON state record beside it — the connection id, service
origin, environment, case, registries, `replaces`, and phase — from which `--resume`
continues. Neither holds an issued secret, which lives only in the overlay.

Follows `market-storefront administrator create-key`. Decided by the owner, relayed by the
coordinator.

### D9 — `check` is read-only and composes the existing checks

`check` runs the existing Payments and Mediation access checks, the settlement preflight,
the registry write-key check (D3), the storefront endpoint's reachability and, for a paid
connection, payout status. It prints one JSON document that carries no secret, and exits 1
on any failure. For a connected storefront it also sends the report as
`arkhai.storefront-connection-checks.v1`, which the provider keeps as the storefront's
claim. The vocabulary of check names, codes and actions is SCM's, stated in the
`seller-connection` specification; a check not run is `not_run`, never `ok`.

Decided by the owner, relayed by the coordinator.

### D10 — Replace and disconnect

- **Replace.** `connect --replace` starts a connection naming the current one as
  `replaces`, installs over the old values with its own backup (D1), and acknowledges as D2
  says. A failed check restores the backup and lets the replacement lapse, so the provider
  revokes its keys and the replaced connection keeps its own.
- **Disconnect.** `disconnect` sends the signed disconnect first, and removes the
  connection's values from the overlay only once it answers `revoking` or `disconnected`.
  A connection service that cannot be reached changes nothing locally, and the command is
  repeated.

Decided by the owner, relayed by the coordinator.

### D11 — Package placement

A thin client kit holds the vendored contract (D4), the seller-services verifier (D7) and
the connection service's client, as `kit/arkhai-payments` holds Payments'. The lifecycle —
install, state, verification and readiness — goes in `core/storefront`, and both seller CLIs
register thin commands, as `administrator` does. `make check-architecture` confirms the
placement.

Decided by the owner, relayed by the coordinator.

### D12 — Manual setup and manually owned values are kept

A manually configured storefront works as before, and no staff path changes. The CLI never
overwrites a value it did not install: a registry, Payments or dispute key already in the
overlay without the connection's mark is refused, naming the setting, unless the seller
passes `--replace-manual`; its old value then goes to the operation's backup. The CLI asks
the provider to revoke nothing it did not issue.

Decided by the owner, relayed by the coordinator.

### D13 — Connecting never publishes

No step of `connect`, `verify`, `check`, replace or disconnect writes a listing. The first
publication of an offer stays the seller's, through `retain-compute-publication-approval`'s
approval.

Decided by the owner, relayed by the coordinator.

### D14 — Compatibility

The commands, the `[StorefrontConnection]` section, the status field, the readiness
blocker and the registry route are all new against `marketplace-v0.5.0`, so no migration or
compatibility path is needed. A storefront configured without a connection reads its
configuration as before. A registry older than D3's route leaves registry keys `installed`
(D3).

Decided by the owner, relayed by the coordinator.

### D15 — Test levels and doubles

Provisional, for planning and review to confirm:

- **Unit:** the overlay merge and its refusals, the state record, the check vocabulary.
- **Integration:** the registry route on SQLite and PostgreSQL; the payout blocker in the
  storefront's preflight.
- **Application integration:** both CLIs against a double of the connection service whose
  every message comes from the vendored vectors (D4), with VM and bare-metal fixtures, through
  missing, expired and denied approval, a lost redeem reply, an interrupted install, a
  duplicate acknowledgement, a failed replacement and disconnect.

No live provider, account, registry or credential operation, and no full VM run while the
integrated Webapp validation uses the VM.

Decided by the owner, relayed by the coordinator.

### D16 — Implementation cadence

Two rounds, each reviewed before the next:

1. **Round 1, two sessions, coupled to nothing of the provider's.** First, the registry
   write-key check route (D3) and the status field (D2). Second, the install, backup and
   resume machinery (D1, D8, D12) and `check` (D9).
2. **Round 2, two sessions, once the provider's reviewed fixture is published (D4).**
   First, the client kit, discovery, and `connect`, `verify`, replace and disconnect in both
   CLIs (D2, D5, D7, D10, D11). Second, the payout hold (D6), the check report, and the
   documents.

Decided by the owner, relayed by the coordinator.

## Questions a design answers

| Decision | Authority | Others hold | If it lies or stops |
|---|---|---|---|
| Whether the storefront connects | The seller, approving in the signed-in web app | The CLI shows the code to compare | Denial or expiry installs nothing |
| Which keys are valid | Their issuer: the registry, the payments service | The overlay holds a copy | A key that fails its check is never acknowledged `verified` |
| Where a key may be used | The signed seller-services document | The local configuration names an origin | A configured origin other than the signed one is refused (D5) |
| Payout readiness | The payments service, through the connection service's signed answer | The storefront's blocker | Unknown or expired fails paid publication closed (D6) |
| What the storefront runs on | The running storefront's signed status | The CLI's state record | No `verified` acknowledgement until status names the connection (D2) |

## Risks / Trade-offs

- A secret overlay edited by hand and by the CLI can be changed between reads; the stale
  original is refused and the operation repeated.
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

- **A Kubernetes Secret writer.** Revisit when chart sellers ask to connect without loading a
  file into their Secret.
