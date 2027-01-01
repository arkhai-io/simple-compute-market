# Operator Handbook

This handbook is for the operator of a deployment: the formats of the documents
a deployment is given, the procedures for changing them, and the steps for
upgrading and recovering a site. It describes the system as it is and is
corrected in place when the system changes.

It sits beside three other kinds of document:

- [`docs/development/DEPLOYMENT_AND_CONFIG.md`](development/DEPLOYMENT_AND_CONFIG.md)
  says how a service resolves its configuration and how that maps onto
  Kubernetes and Compose.
- The specifications under [`openspec/specs/`](../openspec/specs/README.md) are
  the contracts: what a service must do, stated as requirements and scenarios.
  Where this handbook and a specification disagree, the specification is right
  and this handbook is corrected.
- The seller quickstarts, [`seller-quickstart.md`](seller-quickstart.md) and
  [`bare-metal-seller-quickstart.md`](bare-metal-seller-quickstart.md), and the
  registry's, [`indexer-quickstart.md`](indexer-quickstart.md), walk through a first
  deployment with the Helm charts.

## Definition documents

The provisioning service can be given three documents describing what its site
holds: a pool document, a host document, and a capacity document. A fourth, the
relay document, belongs to the VM domain; this chapter covers the first three.
Each is a YAML file mounted like any
configuration file, named by its path setting, and under Helm supplied as the
provisioning chart's `definitions.<kind>` value, which the chart renders,
mounts, and names for the service. The method every kind follows is
[`definition-documents.md`](guidance/engineering/definition-documents.md); the
order startup imports them in, and how each kind here applies the method, are
`physical-provisioning`'s
["Definition documents"](../openspec/specs/physical-provisioning/configuration.md#definition-documents).

What that method means for running a site:

- **Editing a mounted document and rolling the deployment applies the edit.**
  Under Helm, a release that changes a `definitions` value changes the
  ConfigMap, whose checksum rolls the pod.
- **Restarting against an unchanged document changes nothing**, so whatever you
  have changed through the API survives a restart, an eviction, or a crash.
- **A document the service cannot apply keeps it from starting.** It names
  every problem, records nothing, and tries the document again on the next
  start.
- **An import through the API reconciles whatever startup last applied**, and
  records nothing startup reads: the next start still applies a mounted
  document only if it changed.

### Validate a changed document before the release that mounts it

The provisioning chart replaces its pod with the `Recreate` strategy, so a
release whose document the service refuses leaves nothing serving until the
document is corrected. Before such a release, submit the changed document to its
validation route, which reports the same problems against the site's live state
and applies nothing:

| Document | Validate | Apply |
|---|---|---|
| Pools | `POST /api/v1/pools/validate` | `POST /api/v1/pools/import` |
| Hosts | `POST /api/v1/hosts/definitions/import` with `"validate_only": true` | the same, without `validate_only` |
| Capacity | `POST /api/v1/capacity/definitions/import` with `"validate_only": true` | the same, without `validate_only` |

Each takes the document's text as `yaml_text`, and each admits the
administrator alone. A clean validation is the release's go-ahead; a refusal
names each problem by its location in the document.

### Pool definitions

A pool document holds a top-level `pools` list. It is configured by
`pool_definitions_path`, under Helm `definitions.pools`:

```yaml
pools:
  - id: whole-host-california
    label: Whole Host California
    provider: bare_metal.ansible
    enabled: true
    policy_tags:
      deliverable_modes: [bare_metal]
      advertisable_modes: [bare_metal]
      capacity_backing: backed
      region: California, US
    provider_config: {}
```

The contract is
[`openspec/specs/resource-pool-management/spec.md`](../openspec/specs/resource-pool-management/spec.md).

- **The document is the whole set.** A pool it stops naming is disabled, never
  deleted. It need not name any particular pool, `default` included, and any
  pool may be disabled.
- **Pools come first.** A mounted pool document creates its pools, with their
  providers, before any host or capacity declaration can name them. One that is
  missing or cannot be applied fails startup, and the seed does not stand in for
  it.
- **Every entry declares `advertisable_modes` and `capacity_backing`** in its
  `policy_tags`; nothing defaults either, and an entry lacking one is refused
  with the rest of its document. After the pool document, startup checks every
  stored pool and refuses to start, naming each pool, if any lacks valid
  declarations. A pool written without them by an older release is repaired by a
  changed pool document that declares them, since the document is imported
  before the check; an unchanged document is not applied again, so it neither
  repairs nor trips the check on its own. The API-credits service seeds its own
  pool with both declarations and checks its pools the same way.
- **A pool's provider is fixed at creation.** A changed document naming another
  provider for an existing pool is refused whole: validation reports
  `provider_immutable` at that entry's `provider`, import applies nothing, and a
  start with it fails naming the entry. See "Moving a pool's members to another
  provider" below.
- **A VM pool may state the shapes its listings are sold in**, as
  `listing_shapes` in `policy_tags`, mapping an offering mode to family-grouped
  shapes: `listing_shapes: {vm: [{gpu: {count: 1, model: H100}, memory: {gib:
  32}}]}`. The pool write checks only their structure; the storefront judges
  whether their families exist, and reports a shape it cannot read while holding
  that pool's listings. A pool stating no shapes publishes the VM default: one
  GPU-only shape per GPU count, per GPU model, from the members declaring GPUs.
  A shape need not state GPUs — `{cpu: {count: 8}, memory: {gib: 32}}` sells a
  VM without GPUs on any member with the vCPUs and memory free, a GPU host
  included — but the default generates none, so a VM pool whose enabled members
  declare no GPUs publishes nothing until it states shapes, on its hint or a
  storefront override; system status reports such a pool once, by site and
  pool, under `publication_derivation` as `listing_shapes_required`.
- **A shape commits only what it states.** A reservation holds every quantity
  the shape states. A dimension it omits is outside the listing's commitment:
  the VM pool's configured defaults (`default_vm_ram`, `default_vm_vcpus`,
  `default_vm_disk_size`) supply it where set, and otherwise the provisioning
  playbook does. Keep capacity for every dimension a pool's shapes omit.
- **A pool states its delivery deadline**, as `delivery_deadline_seconds` in
  `policy_tags`: a positive whole number of seconds, or `none`. A pool stating
  nothing takes its provider's default, 1800 seconds for `vm.ansible` and 7200 for
  `bare_metal.ansible`; under a provider declaring none, as the API-credits
  service's, it has none. The value a pool resolves is the longest delivery
  deadline a deal committed to it may have accepted, a commit asking for more being
  refused; the deadline of a commit that carries none; and the most a storefront
  publishes for the pool's listings, capping its clause's deadline at it and
  publishing it where the clause states none. `none` contributes none of these,
  and the site still enforces a deadline a deal accepted ("Leases the storefront
  has not delivered" below). Anything else is refused — zero, a negative, a number
  not written as a whole integer (`1800.0` included), null, a boolean, another word —
  through the pool API as in a document, whose validation reports
  `invalid_delivery_deadline` at the tag. A change to the tag binds the commits
  after it: a lease's recorded deadline does not move.
- **A pool states how long a rate deal outlasts a funded instant no read
  confirms**, as `unconfirmed_funding_seconds` in `policy_tags`: a positive whole
  number of seconds, or `none`. With `unconfirmed_funding_seconds: 900`, a deal
  whose payment authority last verified it funded through 12:00 has the end of
  its delivery recorded at 12:15 when no verified read made since 12:00 has shown
  it funded further or stopped ("A deal whose funding no read confirms" below). A pool
  stating `none`, or nothing, serves on until a read succeeds; no provider
  declares a default. Anything else is refused as the delivery deadline is —
  zero, a negative, a fraction, null, a boolean, another word — through the pool
  API as in a document, whose validation reports `invalid_unconfirmed_funding`
  at the tag.
  - **The bound is a deal's from its first registration** — a VM payments deal at
    settlement, a bare-metal deal at acceptance — read from the pool its
    listing's binding names. A listing the storefront derives from a pool is
    bound to that pool; one created through the listing route is bound to the
    pool its `capacity_source` names, and one naming only a resource is bound to
    no pool and reads none. Where the storefront cannot read the pool's value —
    it holds no projection yet, as just after it starts, or the value is one an
    earlier site stored without validating it — the deal is delivered with its
    bound unresolved, and each servicing cycle reads the pool again; the first
    number or `none` it reads is the deal's bound. Once a deal's bound is
    resolved, a later change to the tag leaves it as it was.
  - **Choosing N.** The storefront decides on its own clock, and the end it
    records falls at the funded instant plus N whenever the cycle that records
    it runs; that cycle starts the lease's teardown. N, plus the servicing
    interval and the teardown's own time, is therefore the longest the seller
    serves unpaid once funds run out with the payment authority out of reach,
    and N is how long past its last verified funded instant a deal that is in
    fact funded survives an outage: an end the authority's later read shows was
    funded is filed against the seller. Make N longer than the
    payment-authority outages you would ride out, plus the difference between
    the storefront's clock and the authority's, plus how long past a funded
    instant the authority takes to reserve the next period, which its contract
    does not state.

#### The pool seed

A site that configures no pool document and stores no pool, enabled or
disabled, is seeded at startup from the document `pool_seed_path` names. The
packaged default, `seed/pools.yaml` beside the service's `settings.toml`,
declares `vm-default` (`vm.ansible`) and `bare-metal-default`
(`bare_metal.ansible`), each backed and delivering and advertising its own mode,
with no provider configuration, so a VM job in `vm-default` runs the service's
`vm_playbook_path`. The seed pools sell nothing until capacity is declared into
them.

The seed applies once: it records no digest, a site holding pools is never
seeded, and an edit to the seed reaches no existing site. To start a fresh site
with other pools while administering them through the API, point
`pool_seed_path` at your own pool document: put it in the provisioning chart's
`configFiles` (for example as `pool-seed.yaml`) and set `config.pool_seed_path` to
`/app/config/pool-seed.yaml`.

A relative path resolves against the directory of `settings.toml`. An empty
`pool_seed_path` starts a fresh site with no pool. A seed that applies and is
missing or invalid fails startup; where it does not apply it is not read, so a
dangling path never fails a serving site. Start one process against a fresh
database: two starting together can both find no pool, and the second then
fails its start and, restarted, finds the pools and skips the seed.

#### Moving a pool's members to another provider

A pool's provider cannot change, so inventory moves to another provider through
a second pool:

1. Declare the new pool, with the provider you want, in the pool document or
   through the API.
2. Move each host to it: restate the host's entry with the new `pool_id` in the
   host document, or update it through the host API. The move runs the host
   pool-change hooks; the relays' hook refuses moving a host whose relayed
   delivery a buyer holds to a pool dialling another relay, so wait for those
   leases to end.
3. Move each capacity declaration to it once it holds no live reservation: a
   declaration does not move pools while a hold, reservation, assignment, or
   workload is resolved through its pool.
4. Disable the old pool, or stop naming it in the pool document.

### Host definitions

A host document holds a top-level `hosts` list. It is configured by
`host_definitions_path`, under Helm `definitions.hosts`. Each entry has the host
registration API's field names: `host_id`, an optional `pool_id`, an optional
`enabled`, and a `connection` of `kind`, a required `version`, and `public` — for `ssh`,
`ssh_host`, `ssh_user`, `ssh_port`, `public_host`, `public_port`, `key_path`,
and `host_keys`:

```yaml
hosts:
  - host_id: kvm1
    pool_id: vm-default
    connection:
      kind: ssh
      version: 3
      public:
        ssh_host: 10.0.0.5
        public_host: 203.0.113.9
        ssh_user: ubuntu
        key_path: /home/appuser/.ssh/id_ed25519
        host_keys:
          - ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIK0p…
```

The addresses are documentation values. The contract is the
[`physical-provisioning` specification](../openspec/specs/physical-provisioning/spec.md),
and a host's pool rule is resource-pool management's "Explicit valid host
membership".

- **An entry declares its whole host.** It registers the host or replaces all
  of its non-secret state: an omitted `pool_id`, or `pool_id: null`, unplaces
  the host, and an omitted `enabled` enables it. So a host you disabled or moved
  through the API is restored to the document's statement by the next change to
  the document, unless the document restates it. A pool change runs the host
  pool-change hooks, as an update through the API does. `hosts: []` is a valid
  document that applies nothing.
- **An entry equal to the stored host writes nothing.** Equality is judged after
  the connection's codec fills in its defaults — `ssh_port` 22 and `ssh_user`
  `root` for `ssh` — so an entry omitting them equals a host stored with them.
- **Values are typed strictly.** A quoted number, such as `ssh_port: "22"`, is
  refused, as is `enabled: null`.
- **A host the document does not name is left as it is**, its enabled state
  included, and each apply reports it as registered and not named: in the
  startup log, and in the import response's `not_named`. Hosts are never
  deleted. To stop a host, state `enabled: false` in the document or through the
  API. Disabling a host keeps new deliveries off it: a capacity declaration
  naming it, in a backed pool whose provider needs a host, is neither reserved
  against nor scheduled onto, and is projected not enabled, so storefronts close
  its listings. Work already placed on the host keeps it: its create waits until
  the host is enabled, and teardown runs. Enabling the host reopens those
  listings under their original identities. The capacity listing
  (`GET /api/v1/capacity/resources`) still reports each declaration's own
  `enabled`. A declaration naming a host that is not registered is treated the
  same way, so register a host before declaring its capacity.
- **The document names a key; it never carries one.** `key_path` is a file on
  the service's filesystem, which the provisioning chart mounts from the Secret
  `sshKey.secretName` names. An entry naming no `key_path` keeps the stored
  host's protected key, and is refused for a host whose key is a key file, or
  for a new host. An entry stating `connection.secrets` is refused. Registering
  a host with key material is done through the API: `POST /api/v1/hosts` with
  `secrets`, or the INI import route's `embedded` mode.
- **`host_keys` is the host's pin.** It lists the host's OpenSSH public keys,
  each its type and base64 without a comment; an empty list, a malformed key or
  an unknown type is refused, naming the field. The Ansible executor checks the
  host against its pin before every job and connectivity check, and refuses a
  host with no pin ([Capturing and rotating a host key](#capturing-and-rotating-a-host-key)).
  An entry omitting `host_keys` keeps the stored pin, whatever else it changes,
  `ssh_host` and `ssh_port` included, since the key identifies the machine
  rather than its route; an entry stating it replaces the pin. The export
  carries each host's pin, and the INI import, which carries none, keeps it.
- **Every `ssh` connection is version 3.** A host stored at an earlier version
  runs nothing until it is submitted again at version 3: through the host API's
  update (`PUT /api/v1/hosts/{host_id}`), restating every stored public field,
  `key_path` included where the host has one, or an import naming the same key.
  Until then, once any Ansible executor is real, system status's `ansible`
  component is not ready, its reasons naming the host and the version served,
  and the host has no `ssh_keys` entry. The upgrade's migration rewrites every
  stored connection to version 3
  ([What the upgrade from v0.3.0 changes](#what-the-upgrade-from-v030-changes)).
- **A host record describes how to reach a machine, not its hardware.** No host
  write, from a document, an import route, or the host API, declares capacity;
  declare the machine in a capacity document or through the capacity API, naming
  its `host_id`. Work runs only against registered hosts: a host named only in a
  file, or in a document the service refused, is refused at dispatch.

Hosts are imported after pools and the stored-pool check, so every pool an entry
names exists, and before capacity. A site that has never applied a host
document applies the first one configured, as any changed document; a site that
configures none keeps its registered hosts as they are.

#### A refused host move keeps the service down

The relays' host hooks refuse moving a host whose relayed delivery a buyer holds
to a pool dialling another relay, or to no pool, and refuse a host in a
relay-backed pool whose connection address is that pool's relay's. A changed
document making such a write fails the start, and under the chart's `Recreate`
no pod serves while it does, so a buyer's leases cannot drain. Revert the edit
and roll the release again to recover. Validating the changed document first
reports the refusal, coded `pool_change_refused`, without the outage.

#### Exporting and importing the registry

`GET /api/v1/hosts/definitions/export` returns every registered host as a host
document (`application/yaml`), ordered by `host_id`, stating each host's
`pool_id` and `enabled` and no secret; a host holding a protected key appears
with no `key_path`. A host whose connection kind or stored version the service
does not serve gets no entry, so importing the export reports it as not named
and leaves it as it is. Importing an unedited export changes nothing.

`POST /api/v1/hosts/definitions/import` takes `yaml_text` and `validate_only`.
Its response states whether it applied, the created, updated, and unchanged
hosts (`diff`), the registered hosts not named (`not_named`), and every problem
with a `path`, a `code`, and a message. An applying request with any problem
answers 422, carrying that response under `detail`, and applies nothing;
`validate_only` answers 200 with the problems and the planned changes. An
applying request whose commit meets a host another request registered at the
same moment answers 409 and applies nothing; submit it again. The typed family
client's `export_hosts()` and `import_host_definitions()` call the two routes.

#### Upgrading from an INI inventory

The provisioning service reads no INI at startup. `inventory_ini` and
`inventory_path` are retired: a configuration stating either, in any layer and
with any value, an empty one included, refuses to start, naming
`host_definitions_path`. The upgraded service keeps every registered host and,
until a host document is configured, applies none. To upgrade:

1. Before upgrading, drop `inventory_ini` from the provisioning-secrets Secret
   the release mounts, even where it is empty, and any `inventory_path` you set.
2. Upgrade the release. The service starts with the hosts it had.
3. Export the registry with `GET /api/v1/hosts/definitions/export`.
4. Edit the export into the site's host document, and validate it.
5. Set it as `definitions.hosts` and upgrade the release again. The first start
   with it applies it.

#### The INI import route

The Ansible INI inventory remains Ansible's own host list for preparing hosts,
and the input of `POST /api/v1/hosts/import`, which registers its entries on a
running service. The route keeps the INI format's rules and is not a
reconciled declaration: it reads and records no digest, and it upserts. An
entry's `pool_id=<id>` places or moves the host, an empty `pool_id=` unplaces
it, and an entry with no `pool_id` leaves an existing host's pool unchanged and
a new host unplaced. `public_host=` and `public_port=` name the address and
port a buyer reaches the host on, each falling back to the connection's own;
like `ansible_port=`, a `public_port=` that is not a port from 1 to 65535
rejects its entry with a warning, while the other entries are imported. An
entry's `gpus=` and `gpu_model=`, like every variable the parser does not read,
are ignored without a warning.

#### A host's protected key no longer decrypts

A key registered with a host is protected under the service's
`ssh_decryption_key` and decrypted only for the operation that uses it. Under
another key — after the key is rotated, or the database is restored into a
deployment holding a different one — or with none configured, it cannot be
decrypted, and every surface names the host with one message, carrying no
ciphertext or key material:

```text
host 'kvm1': its protected private key cannot be decrypted under the configured ssh_decryption_key; restore the ssh_decryption_key it was protected under, or submit the host's private key again
```

- **A job against the host fails and is not retried**, its error carrying the
  message after `Internal error: `, since a retry meets the same configuration.
  No playbook starts, and nothing the job wrote remains.
- **Its connectivity check** (`GET /api/v1/hosts/{host_id}/connectivity`)
  answers `reachable: false` with the message as its `detail`, and runs no
  ping.
- **System status** (`GET /api/v1/system/status`) reports the `ansible`
  component's `ssh_keys` entry for the host, `<encrypted>`, with `exists:
  false`. Once any Ansible executor is real, the message is among the
  component's `not_ready_reasons` and the component is not ready; every other
  host is reported as it would be without this one. Readiness decrypts each
  enabled host's key in memory to say so, and writes nothing.

To recover, restore the `ssh_decryption_key` the key was protected under, or
submit the host's private key again under the configured key: update the host
through `PUT /api/v1/hosts/{host_id}` with a connection carrying the key in its
`secrets`, which replaces the whole connection, or import it through the INI
import route's `embedded` mode. A host document cannot carry a key. With no
`ssh_decryption_key` configured, the message says so. No private key can be
submitted until a key is configured to protect it, but it need not be the
original: configure the key the host's key was protected under, which recovers
every host it protected, or configure a new one and submit each affected host's
private key again.

#### Rotating the key that protects stored secrets

`ssh_decryption_key` protects three kinds of secret the provisioning service
stores: a private key registered with a host, each relay's admission token, and
each relay's grant-signing keys, active and staged. A stored value carries no key
id, the service reads every one under the single configured key, and nothing
re-encrypts a stored value. After the key changes, each secret stays unreadable
until it is submitted again. Changing the key ends no session, since it touches
no host and no relay, but every job that needs an unreadable secret fails.

What stops under another key:

- **A host registered with its own key** is refused as the section above says.
  A host reached with the deployment's shared key file is unaffected.
- **A relay's token** is read by every job of a delivery leased on that relay
  before the job runs, its teardown and reclaim included. Each such job fails
  unretried before any playbook starts, with the error `Internal error:` and
  no text after it; with no key configured the error is `Internal error: No
  at-rest encryption key is configured.` and the rest of that message. A
  teardown that fails this way counts as never started: it runs again up to
  `teardown_rerun_limit` times, failing each time, and its lease then reaches
  `release_failed`. A new delivery on a pool whose relay is enabled fails at
  fulfillment, where the pool's configuration is read for execution.
- **A relay's grant keys** cannot sign, so a job adding a proxy fails the same
  way. Grants signed earlier are unaffected: they are on the hosts, and the
  relay's plugin checks them against public keys.
- **No read reports a relay's secrets unreadable.** A relay's read answers
  `token_configured: true` and lists each key's `kid` and public half under any
  `ssh_decryption_key`, and system status reads no relay secret.

How each is submitted again:

- **A host's key**: as the section above says, at any time.
- **A relay's grant key**: stage and activate a new key, at any time
  ([`VALIDATION_RUNBOOK.md`, "Rotate keys and change admission policy"](development/VALIDATION_RUNBOOK.md#rotate-keys-and-change-admission-policy)).
  A relay refuses to stage a key it holds or has held, so the key it cannot
  read is replaced, not staged again. Once the new key is active the
  unreadable one is listed as retired; keep its public key in the plugin until
  its `grants_valid_until` has passed or reads null.
- **A relay's token**: `POST /api/v1/relays/{relay_id}/token` with
  `{"token": "<value>"}`. The route compares nothing with the stored value, so
  the token frps already holds may be submitted again. It is refused while the
  relay holds an unreleased lease, whatever the value.

That refusal sets the order. A relay's lease is released by its delivery's
teardown, and the teardown reads the token. A relay that holds a lease when the
key changes therefore recovers in only two ways: the earlier key is restored, or
each of its leases is force-released by hand. A deliberate rotation drains every
relay first.

To rotate the key:

1. Gather what must be submitted again: the private key of every host
   registered with its own key, and each relay's token.
2. Under the current key, drain every relay: disable it with
   `POST /api/v1/relays/{relay_id}/disable`, then let the deals holding its
   leases end, or end them, until its read reports `drained: true`
   ([`VALIDATION_RUNBOOK.md`, "Respond to a compromised relay credential"](development/VALIDATION_RUNBOOK.md#respond-to-a-compromised-relay-credential)
   gives the routes and what ending a deal costs). Every delivery leased on a
   relay ends before the key changes; a delivery reached without a relay keeps
   running.
3. Configure the new `ssh_decryption_key` and restart the provisioning service.
4. Submit every such host's private key again, and read system status until the
   `ansible` component names none of them. A job against one of these hosts
   fails unretried until its key is submitted.
5. For each relay, submit its token, stage a new grant key, add the staged
   public key to the relay's issuer in the plugin's TOML and reload the plugin,
   then activate the key. A drained relay's retired key reads
   `grants_valid_until: null`, so remove its public key from the plugin.
6. Run the admission check under the runbook's "Prove admission before enabling
   a pool", then enable each relay.

When the key has changed while a relay holds leases, restore the earlier key if
it exists: every stored secret is readable again, and the rotation starts over
from step 1. Otherwise end each deal that holds a lease, as the runbook section
says. Its teardown cannot run, so once its lease reaches `release_failed`,
remove from the host what the teardown would have removed and force-release the
lease
(["Teardowns that never started are run again"](#what-the-upgrade-from-v030-changes)
gives the steps). Once the relay holds no unreleased lease, continue from step
5.

A key rotated because it leaked protects nothing it encrypted from whoever also
holds the database. Submit new host keys, a new token and new grant keys in
place of the earlier values; a new token is also set on frps and on every
client baseline, as the runbook section says.

#### Capturing and rotating a host key

The Ansible executor reaches a host only when the key it presents matches the
host's pin, its connection's `host_keys`. Before a job's recorded start it makes
one SSH connection that runs nothing on the host, against a transient
`known_hosts` holding the pin under `[ssh_host]:ssh_port`; a host behind a
management tunnel is checked at its tunnel port. A host is pinned in one of two
ways:

- **State the key** at registration, in the host document or the host API's
  connection, read from the host's console or its provider — on the host,
  `/etc/ssh/ssh_host_ed25519_key.pub` — rather than over the network the pin
  protects.
- **Capture it** once the host is registered. Its connectivity check
  (`GET /api/v1/hosts/{host_id}/connectivity`) reports, for an unpinned host,
  the key the host presents, storing nothing:

  ```json
  {"host": "kvm1", "reachable": true, "detail": "kvm1 | SUCCESS …",
   "host_key": {"endpoint": "[10.0.0.5]:22", "pinned": false,
                "presented": "ssh-ed25519 SHA256:Q1m9xkP3…"}}
  ```

  Compare that fingerprint with the one the host shows you independently, such
  as `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` at its console, and only
  when they match record it, with the `admin` role:

  ```bash
  curl … -X POST /api/v1/hosts/kvm1/host-keys/capture \
    -d '{"fingerprint": "SHA256:Q1m9xkP3…"}'
  ```

  The family client's `capture_host_key(host_id, fingerprint, replace=False)`
  makes the same call. The capture probes the host again and records the key
  only when it presents the fingerprint you named, answering the endpoint and
  the pinned fingerprints. It answers 404 for an unknown host, 422 for a host
  whose connection kind presents no key or for a malformed fingerprint (not
  `SHA256:` and a base64 digest), and, recording nothing, 409 with a `code`:
  `host_key_mismatch`, with the endpoint and the fingerprint presented;
  `host_key_pinned`, with the pinned fingerprints, for a host already pinned;
  or `no_host_key_presented`, with the endpoint and the probe's reason, when the
  probe reached no SSH handshake.

For a pinned host the connectivity check reports whether the key matched, and a
mismatch answers `reachable: false` with the refusal as its `detail`. A probe
that reaches no handshake reports `host_key` null with its reason in `detail`.
Once any Ansible executor is real, system status's `ansible` component is not
ready while an enabled host has no pin, naming the host and its endpoint, and
lists the hosts pending adoption ([What the upgrade from v0.3.0
changes](#what-the-upgrade-from-v030-changes)) in `hosts_pending_key_adoption`,
which do not make it not ready.

**Rotating a key.** State the new keys in the host document or through the host
API, or capture the new key with `"replace": true`. To rotate without a refusal
between, state the old key and the new one together, change the host's key, and
then state the new key alone.

**Recovering a host-key refusal.** A job against a host presenting another key,
or with no pin, fails before its execution starts, unretried, and runs nothing on
the host. Its error names the host, its endpoint, the presented and pinned
fingerprints, and how to recover:

```text
host 'kvm1' at '[10.0.0.5]:22': SSH host key verification refused (presented: ssh-ed25519 SHA256:…; pinned: ssh-ed25519 SHA256:…). Verify the host fingerprint independently and capture or state its host key.
```

Find out why the key changed before trusting it: a reinstalled or replaced
machine, a port forwarded to another machine, or an interception. Once you have
confirmed the new key from the host itself, replace the pin as for a rotation. A
teardown refused this way counts as never started, so it runs again under a new
job once the host is pinned, while its lease stays `releasing`
([`physical-provisioning`, "Proof-driven release"](../openspec/specs/physical-provisioning/architecture.md#proof-driven-release)).
A key that changes
between that check and the playbook fails the playbook as started, and a teardown
so failed waits for you to verify the host and force-release its lease.

### Capacity definitions

A capacity document holds a top-level `resources` list. It is configured by
`capacity_definitions_path`, under Helm `definitions.capacity`. Each entry is a
whole declaration with the registration API's field names — `resource_id`,
`pool_id`, `resource_type`, and a `capacity` map of at least one dimension, plus
optional `resource_subtype`, `host_id`, `attributes`, and `enabled` — and
applying it has exactly the effect of the same
`PUT /api/v1/capacity/resources/{resource_id}`:

```yaml
resources:
  - resource_id: compute-kvm1
    pool_id: vm-default
    resource_type: compute.gpu
    host_id: kvm1
    capacity: {gpu_count: 8, vcpu_count: 192, ram_gb: 2048}
    attributes: {gpu_model: H200, region: "California, US"}
```

The contract is the `physical-provisioning` requirement "Capacity definitions
are imported from a mounted document" and the
[`site-capacity` specification](../openspec/specs/site-capacity/spec.md); what a
storefront publishes from a declaration is in the
[`storefront-publication` specification](../openspec/specs/storefront-publication/spec.md).

- **An entry replaces the declaration it names.** A field it omits is cleared,
  not kept: an entry adopting a declaration the upgrade migration derived from a
  host's GPUs restates its `host_id`, and an omitted `enabled` re-enables a
  declaration disabled through the API. A declaration the document does not
  name is left as it is; disabling one is an explicit `enabled: false`.
- **An entry equal to the stored declaration writes nothing** and emits no
  capacity event, so reapplying a document, or one changed only in comments or
  layout, does not make storefronts republish.
- **Validation is strict and whole.** A quoted number is an error. Every
  structural problem is reported with its location, and a document with any is
  checked no further; a structurally valid document reports every refusal
  stored state decides — an unknown pool, a host another declaration already
  names, a move between pools while the declaration holds a live reservation.
  Any problem applies nothing.
- **Exchanging hosts between two declarations takes two imports**, because
  entries apply in order and the first would briefly name a host the second
  still holds, which is refused.
- **Every declared attribute is published to storefronts.** Attributes are the
  categorical facts claims match (`gpu_model`, `region`); none may repeat a
  declaration field such as `host_id`.
- **For VM, state a region twice: on the pool, which listings advertise, and on
  its declarations, which reservations match.** A VM listing's claim requests
  the region and model it publishes, so a pool whose listings claim a region or
  model no member declares publishes nothing and is reported per pool. A pool
  stating no region is held: nothing new publishes, its listings are neither
  refreshed nor closed except for availability, and system status names it
  (`pool_region_missing`).
- **A bare-metal declaration describes one whole machine.** Set
  `capacity.units` to `1`, and state its hardware under the compute family's
  capacity names — `gpu_count`, `vcpu_count`, `ram_gb`, and `disk_gb` — with
  `attributes.gpu_model` naming its GPUs. State `gpu_count` and `gpu_model`
  together or not at all: a machine without GPUs omits both. A declaration
  stating `gpu_count: 0`, one GPU field without the other, or nothing besides
  `units` cannot be read as a shape, so its storefront publishes nothing from
  it, holds its listing, and reports it by name. The machine's pool must state
  a `region`. Do not put authoritative hardware in `bare_metal_publication`:
  publication-only data is never a source of the listing's shape.

## Ansible configuration

The provisioning service runs every playbook and connectivity check under the
Ansible configuration it exports as `ANSIBLE_CONFIG` at startup: the file the
profile's `ansible_cfg` names, used as it is, or, when `ansible_cfg` is empty,
the configuration packaged with the service's Ansible distribution. The
contract is the `physical-provisioning` requirement "Ansible output is kept only
redacted unless an operator configures otherwise".

A configuration of your own also decides where Ansible finds its collections: one
stating `home` or `collections_path` must keep `/home/appuser/.ansible/collections`,
where the image installs them, on that path. The shared roles the playbooks name are
found through the service's `ansible_roles_path` whatever the configuration states;
set it in a profile only where the roles are not at the image's path.

- **The packaged configuration keeps no log file.** Ansible's output is kept
  only where the service redacts it: a job's logs, and a connectivity check's
  result.
- **A job's logs are redacted** with the value of every `password` field and of
  the secret fields the job's domain names, an SSH identity-file argument, and
  an `sshpass` password replaced.
- **A connectivity check's result is redacted** the same way, with the generic
  fields only: its detail, whether Ansible's output or the text of an error
  running it, carries no `password` value, identity-file path or `sshpass`
  password. A probe runs no domain's playbook and names a key only by the path
  of a transient file, so no other secret reaches it.
- **To keep Ansible's own log, name a configuration of your own.** Point
  `ansible_cfg` at an `ansible.cfg` stating `log_path`. The service exports it
  unchanged and sets no `ANSIBLE_LOG_PATH`, so Ansible writes its log where
  that file says. The log receives Ansible's unredacted output, including any
  value a role prints, and it is written in the provisioning container, which
  is the Ansible controller, never on a managed host: whoever can read that
  container's filesystem can read it. Your file replaces the packaged one whole,
  so restate any of its settings you rely on.
- **Host-key verification is rendered per host, and no configuration turns it
  off.** Each inventory line the service writes states
  `ansible_host_key_checking=true`, `ansible_ssh_args` with the service's own
  baseline, and `ansible_ssh_common_args` naming the job's transient
  `known_hosts` with `GlobalKnownHostsFile=/dev/null` and
  `StrictHostKeyChecking=yes`. Host variables outrank any configuration, so a
  file of your own stating `host_key_checking = False`, or its own `ssh_args`,
  changes neither, and neither does the packaged configuration's own
  `host_key_checking = False`
  ([Capturing and rotating a host key](#capturing-and-rotating-a-host-key)).
- **Your configuration's callbacks still load.** Every playbook runs with the
  service's failure-records callback on Ansible's callback path, in front of the
  `callback_plugins` your file names (or Ansible's defaults), and the service sets
  no enabled callbacks and no stdout callback. A stdout callback or notification
  callback your file names, from a directory it names, runs as it would without
  the service, and the job's failure is classified the same whatever your output
  looks like ([Reading a job's failure class](#reading-a-jobs-failure-class)).
- **`additional_non_retryable_errors` marks failures not to retry.** List
  substrings in the profile's `additional_non_retryable_errors` (default empty).
  A failed attempt is not retried, whatever its class, when one of them occurs,
  ignoring case, in the failed task's message (`msg`), its standard output or
  standard error, as Ansible recorded them for the last failed or unreachable
  task neither ignored nor rescued, or in the failure's classified message — the job view's
  `failure.message`, which a timeout or a run that recorded no task also has.
  Entries for the failures the service already refuses to retry change nothing;
  use it for a failure that a retry meets again on your hosts, such as
  `"disk quota exceeded"`
  ([configuration](../openspec/specs/physical-provisioning/configuration.md#non-retryable-failure-messages)).

## Operator events

The provisioning service records, as events, the state changes an operator may
want to know of: a lease whose release failed, a teardown attempt held for your
repair, a job that finished, a lease that ended, capacity that was released. It
delivers the ones your routes select to the sinks you configure, and serves every
event and each destination's delivery state to its administrator. Events reach your
sinks only through the routes you configure, with one exception: a sink you name as
`finally` also receives each abandoned delivery, one a sink gave up on or one owed to
a sink you removed, whatever your routes say. The signed lease-end reports and
capacity-released callbacks to your storefront are delivered whatever your routes say
too ([Lease-end report delivery](../openspec/specs/physical-provisioning/architecture.md#lease-end-report-delivery)).
The settings are
[`physical-provisioning`'s "Operator events"](../openspec/specs/physical-provisioning/configuration.md#operator-events),
and the kinds, with what each carries, are
[`operator-events.md`](guidance/repository/operator-events.md#the-provisioning-services-operator-events).
Every route below needs the `admin` role, and each has a typed method on
`SyncComputeProvisioningClient` (and `ComputeProvisioningClient`), named beside it.

### Reading a job's failure class

A failed job attempt is classified, and the job view (`GET /api/v1/jobs/{job_id}`,
`get_job`) carries the latest failed attempt as `failure` beside `error`: its
`code`, the class; a `message` naming the host, the task and what failed;
`retryable`; and `details` — the host, task, play, role, module and `rc`, and for a
domain's class its `domain_detail` — redacted as the job's logs are. The run's whole
output is the job's logs (`GET /api/v1/jobs/{job_id}/logs`). A retryable failure is
retried up to `default_max_retries` (3) times, after 60, 120 and 240 seconds at the
default backoff; a failure that is not retryable fails the job at once.

| Class | What failed | Retried | What to do |
|---|---|---|---|
| `cleanup_refused` | A bare-metal reclaim's working-data helper refused to clean, remove or verify, such as an entry another account owns; `details.domain_detail.message` says what | yes | Repair what it names on the host before the retries run out; the same job then completes. A `provisioning.teardown_attempt_held` event is recorded for each held attempt |
| `unreachable` | The host stopped answering during the run | yes | If it persists, find why the host is down or cut off |
| `timed_out` | The playbook ran past `ansible_timeout_seconds` | yes | If a playbook of expected length times out, raise the timeout |
| `task_failed` | A task failed and no domain class applies | yes | Read the message and the logs |
| `authentication_refused` | The host refused the SSH login | no | Fix the key or user the host's connection names |
| `host_key_refused` | The host has no pinned key, or presented another, before anything started | no | Settle its pin ([Capturing and rotating a host key](#capturing-and-rotating-a-host-key)) |
| `playbook_error` | The playbook exited non-zero having recorded no failed task | no | Read the logs: an unparseable playbook or inventory fails this way |
| `not_dispatchable` | The job names no host, an unregistered host, or an action no executor serves | no | Register the host, or correct the request |
| `configuration_refused` | The job's configuration was refused before it ran: its parameters, an undecryptable key, an unusable relay | no | Correct what the message names |
| `internal_error` | Anything else; the service's log has the error | no | Read the service's log |
| `cancelled` | The job was cancelled | no | — |
| `vm_not_found`, `vm_image_locked`, `vm_address_unknown` | The VM's domain is missing, its image is locked, or its address cannot be found | no | Act on the VM host |

`cleanup_refused` is the one class you repair while the job waits: at the defaults
you have about seven minutes from the first refusal, which is why it is the class
that raises `provisioning.teardown_attempt_held` (`action_required`). A teardown that
fails after its retries sends its lease `release_failed` and records
`provisioning.lease_release_failed`, naming the reason, the class and the teardown
job ([A deal ending on a pending release](#a-deal-ending-on-a-pending-release) has
what to do then).

### Routing events to sinks

Configure sinks under `[Events.sinks]`, shaped as a storefront's `[Delivery]`, and
routes under `[Events.routes]`. A route's `where` is an SQL condition over the
event's envelope fields and its kind's attributes, with the event's references as
the table `related`; its `sinks` are the enabled instances that receive what it
selects:

```toml
[Events.sinks]
enabled = ["ops-push", "audit"]

[Events.sinks.ops-push]
sink = "apprise"                    # urls in the Secret overlay

[Events.sinks.audit]
sink = "file"
path = "/var/log/provisioning-events.jsonl"

[Events.routes.held-work]
where = "severity = 'action_required'"
sinks = ["ops-push", "audit"]

[Events.routes.long-jobs]
where = "kind = 'provisioning.job_finished' AND duration_seconds >= 1800"
sinks = ["audit"]

[Events.routes.host-bm-02]
where = "id IN (SELECT event_id FROM related WHERE type = 'host' AND id = 'bm-02')"
sinks = ["audit"]
```

`severity = 'action_required'` routes every event that needs you — a held repair and
a failed release today, and any such kind declared later. Put a sink's secret settings
— an Apprise URL, a webhook URL carrying a token, an SMTP password — in the
provisioning service's Secret overlay (under the chart, the
`config-provisioning-secrets.yml` profile of its runtime Secret), never in the public
`config`: the chart passes `Events` through unchanged, and the service does not
refuse a secret stated there. The service reads `[Events]` at startup and refuses to
start on a route or sink it cannot use, naming it; validate a change on a rehearsal
stack before the release. A sink that keeps failing an event is retried for
`sink_max_age_seconds` (a day by default), then the event goes to `finally`, the
service's log unless you name an enabled sink.

### Reading events

`GET /api/v1/events` (`list_events`) lists the recorded events in sequence order,
filtered by `kind`, `severity` (matched exactly), `subject` and `reference`, the
last two as `<type>:<id>`; `limit` (1 to 500, default 100) and `after`, a sequence,
page through them, and a full page names the next `after` as `next_after`. Each
event carries its kind, severity, subject, `related` references, attributes, a
one-line `summary` and its `details`. For example:

```text
GET /api/v1/events?reference=lease:<reservation>
GET /api/v1/events?kind=provisioning.teardown_attempt_held&subject=job:<job-id>
GET /api/v1/events?severity=action_required
```

The first lists every event of a lease, whoever recorded it: its jobs' finishes, its
end, a failed release, its capacity's release.

### Reading delivery state

`GET /api/v1/events/deliveries` (`get_event_deliveries`) lists each consumer's
destinations: the consumer — `event-sinks` for your sinks, `lease-end-reports` and
`capacity-released` for the storefront — the destination's name, its `state`
(`active`, `parked` with its `state_reason`, or `retired`), how many deliveries are
pending, delivered and abandoned, and its `head`, the next event it owes with its
attempts, last error and next attempt. A destination delivers in order, so a head
that keeps failing holds the events behind it until it is delivered, parked or
abandoned; its `last_error` says why.

### Resuming a parked destination

A storefront that does not take lease-end reports — one answering 404, 405, 501 or
`unsupported`, as an older storefront does — parks its `lease-end-reports`
destination, and its reports wait. The destination is named for the storefront's URL:
`storefront@` and its host, port and path, each `/` of the path written `~`, as
`storefront@storefront.example:8443~seller` for `https://storefront.example:8443/seller`.
Once the storefront takes reports, resume it:

```text
POST /api/v1/events/destinations/storefront@storefront.example:8443~seller/resume
{}
```

(`resume_event_destination(name)`). A name two consumers share needs
`{"consumer": "<consumer>"}` (`consumer=`); an unknown name is refused
`404 unknown_destination`, a shared one without its consumer
`409 ambiguous_destination`, a retired one `409 destination_retired`, and an active
one is answered as it is. The resumed destination receives, in order, the reports it
missed whose events are still retained; a report whose event was pruned meanwhile is
not sent again, and the storefront recovers it by reading the lease, whose signed
reports the service keeps by their own retention. A storefront configured beside or
in place of another is a destination of its own that receives no report recorded
before it; the former one's destination is retired and its undelivered reports go to
the service's log, while staying readable through the lease read.

### Pausing and stepping the delivery worker

The event delivery worker runs every `delivery_interval_seconds` (10 by default):
each consumer's deliveries, then pruning. `POST /api/v1/system/event-delivery/pause`
(`pause_event_delivery`) holds its timer, `POST /api/v1/system/event-delivery/resume`
(`resume_event_delivery`) releases it, and
`POST /api/v1/system/event-delivery/run-cycle` (`run_event_delivery_cycle`) runs one
cycle, paused or not, reporting what each consumer did and what was pruned. A failed
delivery is retried once its backoff has passed — from 10 seconds, doubling to an
hour — so a cycle run before then does not send it.

A pause holds what a lease command would send too. While event delivery runs, a
terminate, retry-release or force-release, or a lease-watchdog cycle, delivers the
storefront's report and callback before it returns. While it is paused, the command or
cycle records them and returns having sent nothing, and they reach the storefront only
when you resume event delivery or run a cycle. A delivery already under way when you pause may still
complete; pause before the commands you mean to hold. While paused,
`GET /api/v1/system/status` reports `event_delivery: paused`, which does not degrade
the service's status.

### A callback the storefront refused

The capacity-released callback goes to the storefront for each release the lease
lifecycle makes, retried until the storefront acknowledges it. A storefront refusing
one outright — 400, 404 or 409, for a reservation it does not hold — has that callback
abandoned at once, and the callbacks after it follow. A signed 409 whose body code is
`request_in_progress` is no refusal: the storefront's first attempt at the callback
still holds its lease, so the callback stays pending, is retried at its next backoff,
and never reaches the log. The abandoned callback is in the provisioning service's
log, a warning on the `eventing.finally` logger:

```text
delivery abandoned: consumer=capacity-released destination=storefront event=<id> last_error=refused: HTTP 404: … envelope={…}
```

The envelope names the reservation in its `subject`. Check the storefront's binding
for that reservation; the release itself stands.

While no storefront URL is configured, the capacity-released callbacks stay pending:
`get_event_deliveries` shows the `capacity-released` consumer's `storefront`
destination with its head failing "no storefront is configured". They are delivered,
in order, once a URL is configured and the service restarted.

## Payments access

A storefront settling in `arkhai.payments.v1` needs three things from its
deployment, beside `[Settlement.arkhai_payments]` in its public `config`: its
payments key, the CA its payments service's certificate chains to when that is
not a public one, and a way to prove the two work together. How the storefront
resolves them is in `settlement-configuration`'s
["Settlement consumer configuration and cutover"](../openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover).

**The key goes in the runtime Secret's overlay.** State it as
`[Settlement.arkhai_payments] api_key` in the `storefront.secrets.toml` key of the
Secret the agent's `secret.secretName` names (`secret.secretName` at the top level
of the bare-metal chart), beside the wallet key:

```toml
[Settlement.arkhai_payments]
api_key = "<the seller's payments API key>"
```

No chart value carries the key, and the values schema refuses `api_key`,
`api_key_env`, and any `[[DisputeCredential]]` entry in public `config`; a
dispute credential the storefront needs goes whole in the same overlay. A Secret
written without the key still deploys: the storefront reports its payments
readiness blocked by `arkhai_payments.api_key_missing`.

**A private CA is a ConfigMap the deployment supplies.** Put the PEM bundle in a
ConfigMap key, or a Secret key, and name it with the agent's `caBundle`:

```yaml
caBundle:
  configMapName: payments-ca-bundle   # or secretName, never both
  key: ca-bundle.pem
```

The chart mounts it and sets `[Settlement.arkhai_payments].ca_bundle_path` to the
mounted file; a `config` stating another path, or stating no payments section, is
refused at render. Only the payments client trusts the bundle. The chart has no
default and creates no ConfigMap: a pod naming a missing one never starts. A
service with a publicly trusted certificate needs no `caBundle`.

**Prove it with `check-payments`.** Set the agent's `tests.paymentsAccount` to the
seller's payee account, and `helm test <release>` runs the agent's
`<agent>-payments-check` pod: `market-storefront check-payments --account
<account>` (`bare-metal-storefront check-payments` for the bare-metal chart) from
the storefront's own image, configuration, overlay, credential and CA mount. Rerun
it after any change to the key, the CA or `service_url`. When the exact conditions
of the running pod matter, run the same command in it:

```console
kubectl exec deploy/<storefront deployment> -- market-storefront check-payments --account <payee account>
```

It prints one JSON line and exits 0 when the read succeeded:

| `step` | What failed | Look at |
|---|---|---|
| `configuration` | the storefront cannot read its configuration, or the section is absent, invalid or disabled, names no `service_url` or no key, or its CA bundle cannot be loaded | `config`, the overlay, the `caBundle` source |
| `credential` | the variable a buyer-style `api_key_env` names is unset, empty, or not a single-line key | the overlay: a storefront states `api_key` |
| `transport` | the service could not be reached over a trusted connection, or answered outside its contract | `service_url`, the network path, the CA bundle |
| `refused` | the service refused the read; `code` is its error code | the key, and that `--account` is the key's own account |

The line never contains the key.

**A dispute authority is proven with `check-mediation`.** Each storefront has the
command: `market-storefront check-mediation --origin <origin>`,
`bare-metal-storefront check-mediation --origin <origin>` and
`apicredits-storefront check-mediation --origin <origin>`. It makes one
authenticated read of the authority's respondent listing, with the
`[[DisputeCredential]]` whose `origin` is exactly that one, then reads the
authority's public description and checks that it holds the rule system the
storefront's options under that authority name. Run it in the running pod:

```console
kubectl exec deploy/<storefront deployment> -- market-storefront check-mediation --origin <authority origin>
```

A credential for an authority whose certificate chains to a private CA names the
bundle as `ca_bundle_path`, a file the pod mounts; the chart's CA mount,
`/etc/arkhai/ca/ca-bundle.pem`, serves when the same bundle covers it. The VM chart
also runs the check as a Helm test: set the agent's `tests.mediationOrigin` to the
authority's origin, and `helm test <release>` runs the agent's
`<agent>-mediation-check` pod.

**Nothing runs the check for you, and a wrong rule system cannot be corrected in a
deal.** The authority refuses no rule system's name: under one it does not hold, a
deal's cases take its default, and the name in an accepted Agreement stays. A
storefront publishes and trades as soon as it restarts, so the name is made right
before the check, not by it:

1. Whoever writes a name, in the storefront's own `[[Dispute]]` entry or in a
   registry's recommendation, copies it from `rule_systems` in the authority's public
   description, which its origin serves at `/`.
2. Run `check-mediation` as soon as the storefront has restarted with the name, its
   own or a recommended one; a storefront started by hand is checked before it
   starts, since the command needs no running server. Run it again after any change to
   the credential, its bundle, the entry or the recommendation, and when the authority
   says its rule systems changed.

It prints one JSON line, `{"check": "mediation", "outcome": …, "origin": …}`, and
exits 0 when every step succeeded, 1 when one failed, the line naming the `step` and a
fixed-text `detail`, and 2 on a malformed origin. An `ok` line states the
`rule_system` a case under the storefront's options takes, the one they name or the
authority's default, and `mechanical_rules`, whether that one holds the rules that rule
a seller's own filing without a person: `false` is a seller's legitimate choice. For an
authority the storefront holds a credential for and no longer offers, it says instead
that the storefront's options do not name it. The command files, rules and changes
nothing, and never prints the token:

| `step` | What failed | Look at |
|---|---|---|
| `configuration` | the storefront's configuration cannot be read; no credential, or more than one, names the origin; its identity or origin is refused; its CA bundle cannot be loaded; or the authority describes itself with another account, record key or `params` than the entry the options take | the overlay's `[[DisputeCredential]]`, its `ca_bundle_path`, the pod's mounts; the `[[Dispute]]` entry or the registry's recommendation |
| `credential` | the variable a buyer-style `api_key_env` names is unset or empty | the overlay: a storefront states `api_key` |
| `transport` | the authority could not be reached over a trusted connection, or answered outside its contract | the origin, the network path, the CA bundle |
| `refused` | the authority refused the read; `code` is its error code | the token |
| `registry` | a registry whose recommendation decides the rule system could not be read, or its recommendation could not be | the registry, then run the check again; an entry of the storefront's own needs no registry |
| `rule_system` | the authority does not hold the rule system the options name; the `detail` names it and the default its cases would take | the entry's or the recommendation's `rule_system`, against the authority's description; deals already accepted under the name keep it |

### Changing the payments service mode

Pointing a buyer and a storefront at a live payments service from a test-mode one,
or back, is a cutover: a receipt verifies only under the mode its process is set
to, so a payment deal accepted under the old mode never reaches delivery or
issuance afterwards (`settlement-configuration`'s
["Settlement consumer configuration and cutover"](../openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover)).

1. Drain the open payment deals, letting each reach delivery or issuance, or
   refund them.
2. Set `livemode` in `[Settlement.arkhai_payments]` (`[bare_metal.arkhai_payments]`
   in the bare-metal buyer's configuration file) on both buyer and storefront, in
   the same release that points them at the new service's `service_url` and
   receipt identity.
3. Rerun the storefront's `check-payments` against the new service.

## Serving rate deals

A VM or bare-metal storefront declaring `[Settlement.rate_servicing.arkhai_payments]`
sells on-demand and spot deals paid period by period, with a setup charge where the
declaration states `setup = true` and a clause prices one (["Offering on-demand and
spot" for VMs](seller-quickstart.md#offering-on-demand-and-spot) and
[for whole hosts](bare-metal-seller-quickstart.md#offering-on-demand-and-spot)).
Such a deal runs until a stop at the payment authority — the buyer's, a spot seller's,
its funds running out, its term end, or the dispute authority's — and its storefront
services it for as long as it runs. The storefront's administrator reads its deals
through the signed seller lifecycle routes, each request signed by a principal of
the storefront's `Identity.administrators`:

- `GET /api/v1/admin/lifecycle` lists them a page at a time (`limit`,
  `continuation`), each with its `state`, its `ending` codes, its payment `parts`, its
  `open_cases` and `has_open_extension`;
- `GET /api/v1/admin/lifecycle/{negotiation_id}` reads one: the payment and dispute
  authorities' views (`authority`), the recorded end and physical progress
  (`delivery`), and the filings the storefront sent (`filings`).

### A deal whose funding no read confirms

Where a deal's pool stated `unconfirmed_funding_seconds` when the deal was
registered ("Pool definitions" above), the storefront ends its delivery at its
funded instant plus that bound once no verified payment read made at or after
the instant has shown it funded further or stopped: the payment authority is out
of reach, its answer cannot be verified, or it shows neither. The funded instant
is the deadline of the last verified view the storefront saved: the earliest of
each part's funded instant and any stop the authority has scheduled. One at or
after the Agreement's end leaves the deal to its term end. The end is recorded at
that instant plus the bound, never at the cycle's own instant, with cause
`funding_unconfirmed`, source `pool` and its classification pending, and the
deal's lease is torn down by the cycle that records it, as for any recorded end:
the site holds no deadline of its own for it. The seller's list shows the
recorded end as the deal's `deadline`, and `payment_running` among its `ending`
codes until a read shows the authority's stop.

A later verified read that shows either of these resolves the end; a read showing
neither, or a stop whose own classification is still pending, leaves it pending:

- **The authority's stop at or before the recorded end.** The stop is recorded
  and governs, classified as any stop is (funds running out, for a `terms` stop
  before the Agreement's end), and the pending end is kept as its echo. Nothing
  is filed.
- **The deal funded past the recorded end.** The end is the seller's failure: the
  storefront files `delivery_end` with cause `payee` with the deal's dispute
  authority.

A pool stating `none` or nothing ends nothing this way, and neither does a
storefront that is not running: its leases run on until it returns or an operator
ends them at the site, as "Leases the storefront has not delivered" below says.

### Leases the storefront has not delivered

A deal's delivery deadline is the one its option publishes: its payments clause's,
capped at the deadline its pool resolves, or the pool's where the clause states none
("Pool definitions" above). The storefront enforces it: once a payment read made
after the deadline shows no lawful end before it, the storefront records the deal's
non-delivery, files it with the deal's dispute authority as the payee, and ends its
lease at the site. A storefront that has stopped servicing the deal — it is down,
its loops are held, its database is lost, or the payment authority is out of its
reach, which leaves the deal waiting for a payment read made after the deadline
(`deal-lifecycle`'s
["One end instant, transactional admission"](../openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission)
describes that barrier) — enforces nothing.

**The site reclaims a lease with an activation deadline.** The site's first commit
of a lease records its activation deadline, on the site's own clock: the later of
that commit and the lease's agreed start, plus the delivery deadline the deal
accepted, or plus the pool's where the commit carries none. A lease view shows it
as `activation_deadline_utc`. A lease with no `activated_at_utc` recorded by then is
claimed by the lease watchdog's next cycle, whatever its storefront is doing, and
released through the ordinary guarded release: at once where nothing was
dispatched, once its teardown is proven where a create ran, and `release_failed`,
waiting for an operator as any lease does, where the release fails. The site signs a
lease-end report with cause `activation_lapsed`, the deadline as its
`claimed_deadline` and phase `activation`, delivered to the storefront by the cycle
that claimed the lease, and retried by the event delivery worker where it could not
be ([Operator events](#operator-events)). The storefront keeps the report as
evidence and classifies it by the rules of
[`deal-lifecycle`](../openspec/specs/deal-lifecycle/spec.md), which file one seller's
failure for the deal, never two. An activation the site records before the claim
wins, and the lease then runs to its end. The capacity stays held, and admission
counts it, until the release.

**Keep the site's clock and its storefront's together.** For a lease whose agreed
start follows its commit, the site's deadline and the storefront's run from that
same start read on two clocks, so a site clock ahead of the storefront's reclaims
the lease that much before the storefront's own deadline. Keep the two clocks
within the signing skew every exchange between them already requires, 300 seconds
by default. A delivery the storefront records within that bound of its deadline,
on a lease starting after its commit, is the seller's risk: the site allows no
leeway of its own.

**Watch for leases with no activation deadline at the site.** A lease an earlier
release committed, or one whose deal accepted no delivery deadline in a pool
resolving `none`, has a null `activation_deadline_utc`,
and the site ends it only at its `lease_end_utc`. As the provisioning service's
administrator, list the leases still active, a VM storefront's with
`offering_mode=vm` and a bare-metal storefront's with `offering_mode=bare_metal`:

```text
GET /api/v1/contract/leases?status=active&offering_mode=vm
```

A lease with neither `activated_at_utc` nor `activation_deadline_utc` has no
activation recorded and nothing to reclaim it before its end, and the storefront
activates every lease it delivers before the deal is available. It is overdue once
its `lease_start_utc` plus the clause's `delivery_deadline_seconds` has passed — for
a deal committed after its agreed start, the commitment plus the deadline, at most
the clause's approval window later — or its `lease_end_utc`, if that comes first.
Its `deal_ref.negotiation_id` names the storefront's deal.

**Read the deal at its storefront**, with `GET /api/v1/admin/lifecycle/{negotiation_id}`:

- A `delivery.recorded_end` with progress `end_recorded` or `tearing_down` is a deal
  the storefront is ending; the lease ends when its teardown completes.
- No recorded end: run a servicing cycle,
  `POST /api/v1/admin/lifecycle/deal-servicing/run-cycle`, and read again; each cycle
  services one page of deals, so a storefront holding many may need several. The
  cycle that services the deal with a successful payment read records the
  non-delivery. While the payment authority
  is out of reach no cycle does: prove the storefront's access with
  `check-payments` ("Payments access" above). A storefront whose
  loops are held resumes them with `POST /api/v1/admin/lifecycle/resume`.
- To end the deal at once, `POST /api/v1/admin/deals/{negotiation_id}/interrupt`
  with `{"interruption_kind": "failure", "reason": "<why>"}` records the operator's
  end, files `delivery_end` as the payee, undelivered, and ends the lease.

**End a lease its storefront cannot service.** When the storefront is gone or has
lost the deal, end the lease at the site, as the provisioning service's
administrator:

```text
POST /api/v1/contract/leases/{capacity_reservation_id}/terminate
{"reason": "<why>"}
```

Termination ends the lease now and tears down whatever its fulfillment created;
the capacity returns once the teardown is proven, and a lease left `release_failed`
waits for an operator's `retry-release` or `force-release`. A storefront that later
learns of the termination from the site's report classifies it as the seller's own
withdrawal and files the payee's `delivery_end`, as its deadline would have.

### A deal ending on a pending release

A deal listed `ending` with `release_pending` has a recorded end whose resource the
site has not yet reported released. For a delivered deal the storefront records the
release when the site's provisioning service delivers its capacity-released event. The
service sends that event once the lease's teardown is proven, or once an operator
force-releases the lease, on the request or lease-watchdog cycle that released it,
and its event delivery worker retries it with backoff until the storefront
acknowledges it ([Operator events](#operator-events)). While the service's event
delivery is paused, the request records the event and sends nothing: resume event
delivery, or run a cycle, for it to leave
([Pausing and stepping the delivery worker](#pausing-and-stepping-the-delivery-worker)).
No storefront command clears the code, so clear it at the site, as the provisioning
service's administrator. A site that has stopped serving listings
clears its leases the same way: its provisioning service must be running to answer
these requests and to deliver the event.

Find the deal's lease among the site's leases; its `deal_ref.negotiation_id` names
the storefront's deal:

```text
GET /api/v1/contract/leases
```

Then act on the lease's `status`:

| Lease `status` | What it means | What to do |
|---|---|---|
| `active` | The recorded end is still ahead, or the storefront's termination has not reached the site | Once the end has passed, run a servicing cycle at the storefront, `POST /api/v1/admin/lifecycle/deal-servicing/run-cycle`, or terminate the lease at the site as under "End a lease its storefront cannot service" above |
| `releasing` | The teardown is running, or is being run again | Wait: a lease still `releasing` past `lease_watchdog_grace_period_seconds` becomes `release_failed` |
| `release_failed` | The teardown failed or timed out; `failure_reason` and `failure_message` say which | If the teardown has since finished, `POST /api/v1/contract/leases/<reservation>/retry-release` re-observes it and releases the lease. Otherwise verify the host holds nothing of the deal, removing what the teardown would have removed, then `POST /api/v1/contract/leases/<reservation>/force-release` with a `reason` and `evidence` saying what you checked ([What the upgrade from v0.3.0 changes](#what-the-upgrade-from-v030-changes) gives the steps for a teardown that never started) |
| `released` or `force_released` | The site has released the lease and the storefront has not acknowledged the event | Read `GET /api/v1/events/deliveries`: the `capacity-released` consumer's `storefront` destination shows the callback it owes and its last error. Restore the route to the storefront, or configure its URL if none is; the event delivery worker sends it at its next retry, which `POST /api/v1/system/event-delivery/run-cycle` runs once its backoff has passed. A callback the storefront refused (400, 404 or 409) is not retried: it is in the service's log ([A callback the storefront refused](#a-callback-the-storefront-refused)); one answered a signed 409 with body code `request_in_progress` is no refusal, stays pending and is retried |

A force-release returns the capacity on your word, without a teardown's proof, so make
it only after checking the host. Once the storefront acknowledges the event, its next
list shows the deal without `release_pending`. A deal still `ending` then names what
else it waits for — a payment part still running, a case, an unread authority, or
`filing_unanswered`, a filing of its own the dispute authority has not answered —
each as [What each dispute outcome shows](#what-each-dispute-outcome-shows) says.

### Draining payment deals before a receipt key change

Each environment's payments receipt identity is assumed stable for a deal's life. A
deal approved under an identity stops verifying once that identity leaves the
storefront's configuration — its snapshot reads, its admission, its stored receipt's
revalidation and its refund are each refused — and nothing re-anchors it to a new
key (`settlement-configuration`'s
["Settlement consumer configuration and cutover"](../openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover)).
A rate deal runs until a stop, up to its term, so drain the storefront before the
change:

1. Stop new deals: `POST /api/v1/admin/pause` refuses every new negotiation while
   the storefront goes on servicing its deals. A negotiation already open may still
   become a deal, which step 3 waits for too.
2. Let the running deals end. An on-demand deal ends at its buyer's stop, when its
   funds run out, or at its term end at the latest. A spot deal ends sooner with
   `market-storefront deals preempt <negotiation-id> --operation-key <key>` once its
   notice has run. Let each open once-only payment deal reach delivery or issuance,
   or refund it, as "Changing the payments service mode" says.
3. Wait until `GET /api/v1/admin/lifecycle` lists every payment deal `ended`. A deal
   still `ending` names in `ending` what it waits for, and each code's remedy is in
   [What each dispute outcome shows](#what-each-dispute-outcome-shows). One naming
   `filing_unanswered` holds a `delivery_end` filing of its own that the dispute
   authority has not answered; the filing may yet open a case, so wait for its answer
   too. A deal `repair_required` for a filing the dispute authority rejected never
   reaches `ended`: raise it with the dispute authority by hand, as that section says
   for a changed claim a marketplace 0.4.0 storefront refused. A case can still be filed
   on an ended deal while its dispute window runs; after the change the storefront
   cannot verify that deal's payments, and the case is followed at the dispute
   authority.
4. Change the identity. For the moment of the switch, `receipt_identities` in
   `[Settlement.arkhai_payments]` may list the new identity, as `service_identity`
   names it, beside the old one marked `retiring = true`. A retiring entry must state
   `valid_until`, the Unix second from which it verifies no receipt approved at or
   after it. Removing the retiring entry ends the cutover. Buyers update their receipt
   identity before approving again.
5. Rerun `check-payments`, then resume trading with `POST /api/v1/admin/resume`.

### What each dispute outcome shows

The storefront learns of every decision by reading the payment and dispute
authorities each servicing cycle; neither calls it. A deal with a recorded end is
listed `ended` only once its resource is released, every payment part has stopped
or reached its end, the dispute authority has accepted every `delivery_end` filing
of the deal's own, and the authority's saved view shows no open case
(`deal-lifecycle`'s
["One end instant, transactional admission"](../openspec/specs/deal-lifecycle/architecture.md#one-end-instant-transactional-admission),
"When a deal is ended"). Until then it is `ending`, and `ending` names what is
outstanding:

| Code | What is outstanding | What the operator does |
|---|---|---|
| `release_pending` | The resource is not yet proven released | Clear it at the site: [A deal ending on a pending release](#a-deal-ending-on-a-pending-release) |
| `payment_running` | A payment part has no verified stop or end at the payment authority | See the ruled end with no stop below; otherwise wait for the stop the deal's terms give |
| `case_open` | A case is open at the dispute authority | Nothing: the authority rules or dismisses it |
| `case_unobserved` | The dispute authority has not yet been read | Wait for the next servicing cycle; if it persists, prove the storefront's reach of the authority with `check-mediation` ("Payments access" above) |
| `filing_unanswered` | A filing of the deal's own has no answer from the dispute authority: a `delivery_end` the storefront journaled that is unsent, waiting for the Agreement's start, or of pending or unknown outcome, a claim whose end the authority's clock has not reached among them. `filings` in `GET /api/v1/admin/lifecycle/{negotiation_id}` gives each filing's outcome and its reason | One waiting for the Agreement's start is sent once the start has passed, and a later filing waits while an earlier one is unanswered: wait. A servicing cycle sends a pending or unknown filing again each time it services the deal, under the filing's own operation key, so the authority records it once; run one with `POST /api/v1/admin/lifecycle/deal-servicing/run-cycle` and read the deal again. If it persists, prove the storefront's reach of the authority with `check-mediation` |

What the read and the list show for each outcome:

| Outcome | What the operator sees |
|---|---|
| No case | `ended` once released and every part stopped |
| A case filed by either party | `ending` with `case_open`, the case in `open_cases`, and `has_open_extension` while the authority holds the money it protects. A case filed after the deal is listed `ended` returns it to `ending` at the next read. The storefront answers a buyer's case itself, appending the seller's concurrence or contesting evidence |
| The storefront's own filing — a missed deadline, an operator's failure end, a lease the site ended without it | The recorded end is the failure's, and `filings` lists the filing with its outcome. A payee's `delivery_end` is the claim the authority may rule without a person |
| A changed claim — the storefront's `delivery_end` for an earlier end than a case already on the Agreement claims, such as a site's report of a lease it ended before the buyer's stop | The storefront files it at once as a case of its own: `ending` with `case_open` until the authority rules it, netted against what the earlier case applied, or, at an authority that does not rule such claims mechanically, its operator does ([`deal-lifecycle`'s "External authorities"](../openspec/specs/deal-lifecycle/architecture.md#external-authorities)). Until its own earlier filing is answered it waits, with `filing_unanswered` |
| A changed claim a marketplace 0.4.0 storefront refused | `repair_required`, its filing in `filings` rejected with `repair required: delivery-end revision requires resolved prior rulings and effects`. The rejection stays terminal after the upgrade, and the storefront never sends the claim again, so raise it with the dispute authority by hand: give its people the Agreement, the earlier end in `delivery.recorded_end`, and the site's signed report of it in `delivery.site_reports`, and ask that the claim be ruled against the case already on the Agreement |
| A ruling that ends delivery and stops the rate parts | `delivery.recorded_end` with cause `ruling` at the ruled instant, each part's `final_stop` with cause `authority`, and the teardown; `ended` once released and the case closed. No filing follows a ruled end |
| A ruling that ends delivery with no stop | The recorded end with cause `ruling` and the teardown, but a part still billing: the deal stays `ending` with `payment_running`. The storefront sends no money operation of its own, so the correction is the dispute authority's: raise it with the authority |
| A ruling of reversals only | Delivery goes on; the reversals show in the payment authority's view (`authority.events`) |
| No usable credential for the deal's dispute authority | `repair_required`: supply its `[[DisputeCredential]]` in the runtime Secret's overlay and prove it with `check-mediation` |

Who rules a case is the rule system the deal's Agreement names, or the authority's
default where it names none: a chain of adjudicators, each ruling the case or passing
it on, and the authority's operator for a case none of them rules. How a dispute
authority dismisses and rules cases and its continuity are its own published policy
and procedures; read them where the authority publishes them. An
`arkhai.mediation.v1` authority's public description states its rule systems, its
default and the `contact` where its people are reached, and no time to rule. This
handbook restates none of them.

## Introduction custody on a storefront

A VM or bare-metal storefront composing `contact-exchange.v1` holds each revealed
introduction's two contacts in introduction custody, encrypted under the keyset in
its Secret overlay, `[introduction_custody] keyset`. It deletes them through one
deletion operation, whether the retention sweep, an operator's deletion, a party's
end or restore redaction deletes them, and each leaves the introduction as a
tombstone: the deal and its settled obligation remain, and every later start or read
of the introduction answers the deleted outcome, `410` with code
`introduction_payloads_deleted` and `payloads_deleted_at`. The settings are
[introduction custody's configuration](../openspec/specs/introduction-custody/configuration.md)
and [contact exchange's](../openspec/specs/contact-exchange-settlement/configuration.md).
Every route below is signed by a principal of the storefront's
`Identity.administrators`.

### Reading custody's status

The storefront's signed `GET /api/v1/system/status`, read as its administrator,
carries `introduction_custody`, read when asked, and `null` where the storefront
composes no contact exchange:

```json
"introduction_custody": {
  "retention": {"window_seconds": 2592000, "oldest_overdue_seconds": null},
  "rekey": {
    "primary_key_id": 1524756969,
    "keys": [{"key_id": 1524756969, "introduction_contacts": 24, "held_contacts": 0}]
  }
}
```

- `oldest_overdue_seconds` is how far past the window the oldest introduction still
  holding its contacts is: `null` when none has reached the window, or the window is
  `indefinite`. A number that stays above the sweep's interval means the sweep is
  held, failing or behind; the same status's `lifecycle` reports the
  `introduction_retention` loop's state and its last cycle's outcome.
- `keys` lists every key some stored contact names, with how many contacts of
  unredacted introductions (two to an introduction) and held contacts it holds. A key
  absent from it holds no contact.

### The retention sweep

The sweep is the lifecycle loop `introduction_retention`, run every
`[Settlement.contact] retention_sweep_interval_seconds` while contact exchange is
enabled, its first cycle one interval after the storefront starts. Each cycle deletes
up to 1000 introductions past `retention_seconds`, the longest revealed first. Its
controls use its route name, `introduction-retention`:

- `POST /api/v1/admin/lifecycle/pause` holds every loop at a cycle boundary, the
  sweep among them, while trading goes on; `POST /api/v1/admin/lifecycle/resume`
  releases them.
- `POST /api/v1/admin/lifecycle/introduction-retention/dry-run` previews the next
  cycle, deleting nothing: `eligible`, the obligation references it would delete,
  `eligible_count`, the window and `oldest_overdue_seconds`. The next cycle deletes
  every previewed introduction not deleted meanwhile, and may delete others that
  reached the window since.
- `POST /api/v1/admin/lifecycle/introduction-retention/run-cycle` runs one cycle now,
  held or not, answering `deleted` and the overdue figure after it.

A storefront also sweeps as it starts: after custody's keyset checks and before it
accepts requests, it runs cycles until no introduction past the window remains, so a
storefront down past the window deletes what fell due before any of it can be read,
and a storefront restarted with a shorter `retention_seconds` deletes what is past
the new window. A startup sweep that fails stops the start. It logs how far past the
window the oldest introduction was before it ran, `None` when none was:

```text
[STARTUP] Introduction retention drained: deleted payloads of 3 introduction(s); oldest_overdue_seconds=86400
```

### Ending one introduction

`DELETE /api/v1/admin/introductions/{obligation_ref}/payloads` deletes one
introduction's contacts now, whatever the window says, and answers
`{"obligation_ref", "redacted", "payloads_deleted_at"}`: whether this request
deleted them, and when they were deleted, by it or earlier, or `null` for an
introduction never revealed. A repeat converges. A reference that is not 64
lowercase hexadecimal characters is refused `422`, and a storefront with contact
exchange disabled answers `404`. This is the seller's way to end an introduction; a
buyer ends one with the `introduction end` command of the contact-exchange buyer
commands, and after either both parties read the deleted outcome.

### Rotating the keyset

A storefront loads its keyset as it starts, so each step that changes the keyset
ends with updating the Secret and restarting the storefront. Keys are edited with
Tinkey, whose `AES256_GCM` template makes keys custody admits
([`tools/keyset-aead`, "Editing a keyset with Tinkey"](../tools/keyset-aead/README.md#editing-a-keyset-with-tinkey)):

1. **Add a key and make it primary.** Copy the keyset's JSON from the Secret
   overlay into `keyset.json`, then:

   ```text
   tinkey add-key --key-template AES256_GCM --in keyset.json --in-format json --out-format json --out added.json
   tinkey list-keyset --in added.json --in-format json
   tinkey promote-key --key-id <new key id> --in added.json --in-format json --out-format json --out promoted.json
   ```

   `list-keyset` names the new key's id.
2. **Deploy it.** State `promoted.json`'s text as the overlay's
   `[introduction_custody] keyset`, a TOML multi-line literal string holding it as it
   is (`keyset = '''<the JSON>'''`), update the Secret, and restart the storefront.
   The former primary is still in the keyset, so every stored contact still
   decrypts; new reveals are written under the new key.
3. **Let the contacts move.** The lifecycle loop `introduction_rekey` re-encrypts,
   every `[introduction_custody] rekey_interval_seconds` (3600 by default), up to
   100 introductions and held contacts holding a contact not under the primary key,
   oldest first, writing each only once it decrypts to the value it replaces. To
   move them sooner, `POST /api/v1/admin/lifecycle/introduction-rekey/dry-run`
   lists the next cycle's `introductions` and `held_contacts`, and
   `POST /api/v1/admin/lifecycle/introduction-rekey/run-cycle` runs one now,
   answering `reencrypted`, `held_reencrypted`, `primary_key_id` and `keys`. A cycle
   that meets a contact it cannot decrypt fails naming where the contact is stored,
   keeping what it re-encrypted before it.
4. **Watch the former key empty.** Read `introduction_custody.rekey.keys` in status
   until the former key's id is absent from it: it holds no contact.
5. **Remove the former key.**

   ```text
   tinkey delete-key --key-id <former key id> --in promoted.json --in-format json --out-format json --out rotated.json
   ```

   State `rotated.json`'s text as the keyset, update the Secret, and restart.

A storefront whose keyset lacks a key some stored contact names refuses to start,
naming the key ids:

```text
stored introduction contacts are encrypted under keys the keyset lacks: <key ids>
```

Deploy the keyset that still holds the key, finish step 4, and remove it again. A
disabled key that some stored contact names counts as missing, since only enabled
keys decrypt. A key that
leaked is answered by the same rotation; a copy of the database taken while it held
contacts stays readable to whoever holds both the copy and the key.

### Redacting a restored backup

A restored database holds every contact its backup held, among them contacts the
sweep, an operator's deletion or a party's end deleted after the backup was taken,
and the evidence of those deletions was in the database that was lost. So redact
every contact a restored database holds before the storefront serves it. With the
storefront stopped, run its image's migration command, `market-storefront-migrate`
on VM or `bare-metal-storefront-migrate` on bare metal, with the storefront's
configuration:

1. **Restore** the database from the backup.
2. **Check it** with the command's `--check`. If it reports the database behind, run
   the command with no option, which migrates it: the redaction runs only on a
   database at the image's migrations, refusing any other and changing nothing.
3. **Redact.** `--redact-restored-introductions --preview` prints how many
   introductions it would redact and held contacts it would discard, changing
   nothing; `--redact-restored-introductions` redacts and discards them in one
   transaction and prints the counts, for example
   `the VM storefront: restore redaction redacted 12 introduction(s) and discarded 0 held contact(s).`
   It decrypts nothing, so it needs no keyset.
4. **Start** the storefront. Every introduction it holds answers the deleted outcome,
   and its startup sweep has nothing left to delete. A restored database whose
   contacts were under a key since removed from the keyset starts too, since no
   stored contact names that key any longer.

## Registry secret profile

The registry chart takes the registry's secret settings — the bootstrap key
`REGISTRY_BOOTSTRAP_API_KEY`, which seeds one write-scoped key when the key table
is empty, and the administrator key `REGISTRY_ADMIN_API_KEY` — from a Secret
holding a profile env file, named by `secretProfile`. It mounts the file beside the
profile it renders from its values and appends its profile to `ACTIVE_PROFILES`,
so a setting the file states overrides the rendered one
([`deployment-state`'s "Registry profile configuration"](../openspec/specs/deployment-state/configuration.md#registry-profile-configuration)).

A values file naming `auth.bootstrapKeySecret` or `auth.adminKeySecret` is refused
at render, naming `secretProfile`. To move off them:

1. Create a Secret whose key is `config-<profile>.env`, holding each setting on a
   dotenv line, with any profile name but `production`, the rendered profile's:

   ```console
   kubectl create secret generic registry-secret-profile \
     --from-file=config-secret.env=./config-secret.env
   ```

   where `config-secret.env` holds

   ```
   REGISTRY_BOOTSTRAP_API_KEY='<the bootstrap key>'
   REGISTRY_ADMIN_API_KEY='<the administrator key>'
   ```

   An External Secrets `ExternalSecret` writing that key into that Secret serves
   equally.
2. In the release's values, remove `auth` and name the Secret:

   ```yaml
   registry:
     secretProfile:
       secretName: registry-secret-profile
       profile: secret
   ```

3. Upgrade the release. The pod's environment holds only `CONFIG_DIRECTORY` and
   `ACTIVE_PROFILES`, which reads `production,secret`.

A bootstrap key seeds a key only into an empty table, so moving an existing
registry changes no key it already holds.

## Registry account issuers

A registry authenticates the accounts of buyers who sign in through an account service
only when its operator pins that service's keys, as `config.accountIssuers` in the
registry chart's values
([registry discovery configuration, "Account issuers"](../openspec/specs/registry-discovery/configuration.md#account-issuers)).
The keys are public, so they go in values, never in a Secret, and the registry lists
the issuers in its descriptor's `accountIssuers`. A registry trusting an issuer still
grants no listing or publisher write to an account: those need a write key whenever
`REGISTRY_REQUIRE_WRITE_API_KEY` is on.

1. **Pin an issuer.** Take the issuer's URL, its certificates' audience and its
   current public key, as a JWK with its `kid`, from the account service's operator,
   and state them keyed by the issuer's URL:

   ```yaml
   registry:
     config:
       accountIssuers:
         "https://accounts.example.net":
           audience: "urn:arkhai:market"
           keys:
             - {kty: OKP, crv: Ed25519, kid: "2026-12-a", x: "<the current public key>"}
   ```

   Upgrade the release; the registry's descriptor then lists the issuer in its
   `accountIssuers`. An entry the registry refuses
   ([registry discovery configuration, "Account issuers"](../openspec/specs/registry-discovery/configuration.md#account-issuers))
   stops it at startup naming the entry. The registry Deployment uses the `Recreate`
   strategy, so that leaves no running pod: recover with `helm rollback` to the previous
   release, then correct the values before upgrading again.
2. **Rotate by overlap.** When the issuer announces its next key, add it beside the
   current one and upgrade; certificates signed with either then verify. Once the
   issuer signs with the next key and the longest certificate lifetime the entry
   allows has passed — its `max_lifetime_seconds`, 3600 when unstated — remove the old
   key and upgrade. An overlay that states one issuer changes only that issuer.
3. **Remove a compromised key** by deleting it from the entry and upgrading at once:
   certificates it signed are refused from then on, and nothing at the issuer is
   needed. To stop trusting an issuer altogether, set its entry to `null` in an
   overlay, or delete it.

The registry verifies certificates against these keys alone, never against keys
fetched from the issuer, so a key the issuer serves but the values do not list is
refused until the operator adds it.

## Attributing a registry write to its key

A registry logs one line for every signed listing, publisher or RFQ write its write
rule judges, admitted or refused, once the route has answered: to the logger
`core_registry.writes`, the tag `[WRITE]` and one JSON object, inside the registry's
usual log format
([registry discovery architecture, "Attribution in the logs"](../openspec/specs/registry-discovery/architecture.md#attribution-in-the-logs)).
Every field is on every line, `null` where it does not apply:

```
2026-12-16 10:41:07,530 - core_registry.writes - INFO - [WRITE] {"event": "admitted", "reason": null, "operation": "listing.update", "resource": "lst-9f2", "status": 200, "principal": "ed25519:3b6a…da29", "request_id": "01JFB3Q5R8M2V6X9T4K7N0PZ1C", "exact_retry": false, "granted_by": "write_key", "key": {"id": 4, "name": "acme storefront EU"}, "account": null}
```

`key` names an operator's key by the id and name `GET /admin/api-keys` lists, never
its secret; `principal` and `request_id` are the pair the registry keeps as evidence
of who signed; `resource` is what the write addresses: a listing, a publisher, an
RFQ, a response as `<rfq_id>:<reference>`, an introduction, or a rotation being
retired as `<publisher id>:<nonce>`; `granted_by` is `open`, `write_key` or `account`, and `account` the
authenticated account's issuer and subject. The lines are read from the registry's
container log, saved to a file so each query below reads the same lines:

```console
kubectl logs deploy/<registry deployment> -c registry > registry.log
```

1. **Which key wrote listing L.** Read the listing, `GET /listings/L`, a signed read
   made through the registry's client by a profile that pins the registry's
   authority — the core `market listing show L --registry-urls <the registry's URL>`
   prints it as JSON where no installed domain replaces the `listing` commands: its
   `publication.request` holds the
   `principal` and `request_id` of the signed publication it stands on, and each
   entry of `updates` those of the latest update of its field. Find the line with
   that pair:

   ```console
   sed -n 's/^[^[]* - core_registry\.writes - [A-Z]* - \[WRITE\] //p' registry.log \
     | jq -c 'select(.principal == "<principal>" and .request_id == "<request ID>")'
   ```

   Its `key` is the key that granted the write. To see every judged write and attempt
   on the listing, by any key, select on `.resource == "L"` instead.
2. **Which writes key K made.** Select on the key's id:

   ```console
   sed -n 's/^[^[]* - core_registry\.writes - [A-Z]* - \[WRITE\] //p' registry.log \
     | jq -c 'select(.key.id == <K>) | {event, reason, operation, resource, status, principal, request_id}'
   ```

   A line's `event` is the rule's judgement and its `status` what became of the write.
   A 2xx line is a write that took effect, now or before. Four routes answer a write
   already applied as applied, with a 2xx that writes nothing: a publisher rotation
   repeated with its nonce, a retirement of a retired rotation, a selection of a
   selected response, and an end of an ended introduction, whether or not as an exact
   retry. The request's key is not signed, so such a request may present another key,
   and its line names the key presented with it, not necessarily the key whose write
   applied. The log gives candidates for the applying write's line, not an answer. For
   a selection, they are the 2xx selection lines with the principal and request ID its
   consent record holds, from `GET /admin/rfqs/{rfq_id}`. For a rotation, whose line
   names only its publisher, they are the 2xx rotation lines on the publisher logged at
   or after the rotation's `applied_at`, and for a retirement the 2xx retirement lines
   on its resource logged at or after its `retired_at`, both read from the signed
   `GET /publishers/{id}/identity-rotations/{nonce}` and both UTC; a rotation with no
   overlap retired its old principal itself, its `retired_at` its `applied_at`, so no
   retirement applied it. For an introduction's end, they are the 2xx end lines logged
   at or after the `payloads_deleted_at` the end answers, and there are none when the
   introduction's retention, the operator's deletion of the introduction or a
   restore's redaction ended it. The earliest candidate names the applying key only
   when the applying write left a line and no candidate naming another key was logged
   in the moment after it. A line is written once its route has answered, not at its
   commit, so another request arriving in between can log first; and a write whose
   registry stopped between its commit and its answer leaves no line, nor does one
   whose line has since rotated out of the log, so the earliest candidate is then a
   later request's. Where either can be so, the log cannot tell which key applied the
   write: each key the candidates name was presented with a request the principal
   signed, and an operator revoking for misuse treats each as in use. A 4xx line is a
   write refused before anything was
   written: by the rule, with its `reason`, or, `admitted`, by its route, such as a
   listing another publisher owns; so is a 503, a rotation the registry refused while
   its authority was unset. A 500 line is a write whose outcome is unknown, since a
   route can fail after its commit. For a listing, it took effect when the listing's
   `publication.request`, or an entry of its `updates`, carries the line's principal
   and request ID, and a deletion took effect when the listing is not found; a later
   write replaces that evidence, so once one has, a missing pair settles nothing. For
   any other target, read what the line names: a publisher's identities through the
   client's signed read, `GET /publishers/{id}`, and an RFQ, with its responses' states
   and consent records, from `GET /admin/rfqs/{rfq_id}`. An introduction's end names
   only the introduction, and is settled by ending it again, which answers when its
   contacts were deleted.
3. **Revoking the key.** `DELETE /admin/api-keys/<K>`, with the administrator key,
   revokes it, logging `[API_KEY] revoked key id=<K> name=…` beside the
   `[API_KEY] minted key id=… name=… scope=…` line its minting wrote, or the
   `[BOOTSTRAP] seeded api_keys with the env-provided write key id=… name=bootstrap`
   line of the key the bootstrap setting seeded. From then on, while
   `REGISTRY_REQUIRE_WRITE_API_KEY` is on, a write presenting it is refused with the
   401 an unknown key receives, `"Invalid or revoked API key"`, and logs a WARNING
   line, `refused` with reason `revoked_key`, naming the key and the principal still
   signing with it. A key matching no stored key logs `unknown_key`, and a read-scoped
   key on a write `read_scoped_key`, both at WARNING; a gated write presenting no
   grant logs `no_grant` at INFO, usually a storefront without its key or a buyer not
   signed in. A registry with the setting off judges no write's key, so it refuses
   none; a write-access check, `POST /api/v1/write-access/check`, judges the key it
   presents in either mode, writing nothing, and logs its line, operation
   `write_access.check`, as a write's, a check presenting no key `no_grant` with 401.

The answer lasts only as long as the deployment keeps the registry's logs. The
kubelet rotates a container's log, and `kubectl logs` reads only its newest file,
with `--previous` the container before; the registry Deployment's `Recreate`
strategy replaces its pod on every upgrade that changes it, so the lines go with it
unless the deployment ships container logs elsewhere. Admitted lines are INFO, so
they are written only while the log level, the chart's `config.logLevel`, is
`info`, the default, or lower. An exact retry the registry answers from its first
attempt's recorded outcome writes no line, the first attempt's line attributing the
write; a retry presenting a key revoked since is still answered with that outcome,
its key never judged. A retry a route runs again, such as a publisher rotation's,
writes its own line with `exact_retry` true, naming the key it presented, though the
first attempt applied the write (item 2). A registry stopped between a write's commit
and its answer leaves no line for it, and the listing's stored evidence still names its
principal and request ID. On an open registry every write's line reads `granted_by`
`open` and names no key, leaving the principal as the attribution; a write-access
check's line names the key it judged.

## Issuing a registry key by its issuance id

An automated caller that must survive a lost reply mints a key under an **issuance id**
it chooses, rather than through `POST /admin/api-keys`, whose reply cannot be recovered
([registry discovery architecture, "Recovering a key issuance"](../openspec/specs/registry-discovery/architecture.md#recovering-a-key-issuance)).
Every request here carries the administrator key, `Authorization: Bearer
<REGISTRY_ADMIN_API_KEY>`. The issuance `PUT` and the withdrawal require
`Expected-Registry-Authority: <scheme>:<identifier>`, the principal the registry's
signed descriptor names, and a revoke of an issuance's key sends it too. A registry answering 404 to the issuance path of a
well-formed issuance id serves no issuance.

An issuance id is 1 to 128 characters from letters, digits and `_ . : -`, beginning
with a letter or digit, and compared exactly. Every holder of the administrator key
shares one namespace of them, so choose ids that cannot be guessed and that no other
caller uses.

A caller follows these rules:

- **R1.** Resolve an issuance whose outcome is uncertain only under the same issuance
  id, never by falling back to `POST /admin/api-keys`.
- **R2.** A repeat carries the same issuance id and the same name and scope; other input
  under the id is refused `409 issuance_conflict`.
- **R3.** A repeat answers a receipt with no secret. It is evidence of which key exists,
  not a way to read it again.
- **R4.** Repeat the `PUT` only while you still hold the approval to create that key.
  Once it lapses, send no `PUT` that might mint, and close the issuance by withdrawal.
  A late error or a missing answer never justifies another issuance.
- **R5.** Bind each issuance to one registry. Before the first `PUT` under an id, read
  and verify the registry's signed descriptor, and keep with the id the authority
  principal it names, the registry's origin, and which administrator key it uses (a
  reference to it, not the secret), one that registry alone accepts: no two registries
  share one. A registry that serves no issuance ignores
  `Expected-Registry-Authority`, so a revoke misrouted to one that accepts the same key
  would take effect there. Send every `PUT`, withdrawal and
  revoke of the issuance to that origin with that key, follow no redirect, and state
  that principal in `Expected-Registry-Authority`. Use a key from an answer only after
  checking that its `registry_authority` equals the principal, and revoke only a key id
  taken from such an answer.

1. **Issue.** `PUT /admin/api-keys/issuances/<id>` with `{"name": "…", "scope": "read"}`
   or `"write"`. `201` carries the key's secret, `key`: store it now. `200` is the
   receipt of the key an earlier request under the id minted.
2. **A lost or uncertain answer.** While your approval to create the key holds, repeat
   the same `PUT`; once it lapses, send no `PUT` and withdraw the id (step 4). A `503`,
   `issuance_busy` or `revocation_busy`, is uncertain too: after `Retry-After`, repeat
   the same `PUT`, on the same condition, or the same withdrawal or revocation.
3. **A lost secret.** The registry holds only its hash. Take the key's `id` from the
   receipt, revoke it with `DELETE /admin/api-keys/<key id>`, treat it as retired on
   `204` or on a later receipt showing `revoked_at`, and issue a replacement under a
   new issuance id, while your approval holds.
4. **Withdraw.** `DELETE /admin/api-keys/issuances/<id>` mints and revokes nothing.
   With `key` null, nothing was minted and nothing ever will be under the id. With a
   key, it was minted and the withdrawal leaves it as it is: while its `revoked_at` is
   null it stays usable until you revoke it as in step 3.

**A program that calls these routes** can build against the recorded contract in the
registry package, `core_registry/contract_data/`: the OpenAPI document and the recorded
cases of the issuance, the withdrawal and the revoke
([registry discovery architecture, "The recorded contract"](../openspec/specs/registry-discovery/architecture.md#the-recorded-contract)).
Pin the files by revision and digest, and branch on an answer's status and `code`, never
on its `detail`.

**An operator reconciling an issuance** by its id withdraws it: the answer names the
key it minted, or none, and closes the id so nothing mints under it later. Do this only
when the caller may no longer complete the issuance.

**Before replacing the registry's signing credential**, which changes its authority
principal, have callers withdraw or retire their open issuances where they can. A
repeat, withdrawal or revoke stating the former principal is refused `412
authority_mismatch` naming the new one, and the registry honours no former principal. A
caller verifies the new descriptor before it binds to it.

**After the replacement**, an issuance whose `201` was lost is still recorded under its
id, and withdrawing it names its key. Before withdrawing:

- confirm from your own deployment records that the registry answering is the same one,
  its database carried over and only its credential replaced. A `412`, or a descriptor
  alone, says only who answers now;
- read and verify its new signed descriptor;
- hold the authority to close that issuance id, since a withdrawal is permanent.

Then `DELETE /admin/api-keys/issuances/<id>`, stating the new principal, check the
answer's `registry_authority`, and revoke only the key id the answer names, as in step 3.
A `key` of null means nothing was minted under the id, and nothing will be. Never pick
the key from the list by its name or creation time, and send no `PUT` to find it: had the
first request never arrived, the `PUT` would mint another key.

## RFQs on a registry

A registry offering RFQs holds buyers' requests for compute, sellers' responses and
the contacts each introduction reveals, those contacts in introduction custody
encrypted under the keyset in the registry's secret profile. What it does is
[buyer compute RFQs](../openspec/specs/buyer-compute-rfqs/architecture.md), and its
settings are [that capability's configuration](../openspec/specs/buyer-compute-rfqs/configuration.md).
Every route below is behind the administrator key, `Authorization: Bearer
<REGISTRY_ADMIN_API_KEY>` ("Registry secret profile" above).

### Switching RFQs on and off

The registry chart turns RFQs on by default (`config.rfqsEnabled: true`); the service
itself, run from its defaults, does not. To run a registry with RFQs on:

1. Generate a keyset with Tinkey's `AES256_GCM` template
   ([`tools/keyset-aead`, "Editing a keyset with Tinkey"](../tools/keyset-aead/README.md#editing-a-keyset-with-tinkey)).
2. Add it to the registry's secret profile as one dotenv line, its JSON in single
   quotes:

   ```
   REGISTRY_INTRODUCTION_CUSTODY_KEYSET='<the keyset JSON on one line>'
   ```

3. Update the Secret and restart, or upgrade, the registry. It refuses to start with
   RFQs on and no usable keyset, naming `REGISTRY_INTRODUCTION_CUSTODY_KEYSET` and
   never the keyset's text, and refuses a keyset lacking a key a stored contact names,
   naming the key ids. The descriptor then states `rfqs` `offered` with the
   introduction retention it discloses.

To switch RFQs off, set `config.rfqsEnabled: false` (`REGISTRY_RFQS_ENABLED=false`)
and restart. The registry winds down rather than refusing anything: it starts
whatever custody still holds, needs no keyset, and keeps running the retention sweep
and the deadline worker with their controls, so held contacts are discarded at their
deadlines and introductions redacted at their windows; re-encryption stops, and the
RFQ routes answer `operation_not_served`. The keyset may stay in the profile, unread.
Switching RFQs back on runs the retention sweep until nothing is eligible, then one
deadline cycle, before any RFQ route answers.

### Reading custody's status and stepping the workers

`GET /admin/status` reports, beside the registry's time source, each loop the registry
runs under its name — `introduction_retention`, `rfq_deadline` and, with RFQs on,
`introduction_rekey` — each with whether it is paused (`paused`) and held at its gate
(`at_gate`), and its last cycle; `rfq_deadline` adds `pending_past_deadline`, the
pending responses past their RFQ's deadline not yet settled, which stays above zero
only while the worker is held or behind. Each loop has its own controls under `/admin/lifecycle/<loop>/`:

- `POST …/pause` holds it at its next cycle boundary, and `POST …/resume` releases it;
- `POST …/preview` reports what its next cycle would do, changing nothing: for
  `rfq_deadline` the responses it would expire and the RFQs it would purge;
- `POST …/run-cycle` runs one cycle now, held or not.

A loop the registry does not run answers `404` `loop_not_found`, naming those it runs.
`introduction_retention` and `introduction_rekey` run every hour; `rfq_deadline`
every `REGISTRY_RFQ_DEADLINE_INTERVAL_SECONDS`, five minutes by default. Rotating the
keyset follows the storefront's steps ("Rotating the keyset" above), with the
registry's secret profile carrying the edited keyset and `introduction_rekey`'s
preview and run-cycle in place of the storefront's routes.

### Taking an RFQ down

`POST /admin/rfqs/{rfq_id}/takedown`, with no body, takes an RFQ down for good:
its pending responses are closed, or `expired` once its deadline has passed, and
their held contacts discarded; its introductions are left as they are; its owner
and respondents then read `taken_down`, anyone else an unknown RFQ; and the owner's
open-RFQ slot is freed. It answers the administrator's read of the RFQ. A repeat
answers the same read and changes nothing. No reason is recorded or shown, and no
restore exists. To end an introduction the RFQ already made as well, delete it
("Ending one introduction" below).

`GET /admin/rfqs/{rfq_id}` reads an RFQ in any state until it is purged: the RFQ, its
stored body, its create's request record — against which the body verifies offline,
so it shows who signed what was published — and each response's principal,
reference, state and consent records, naming who consented to what and under which
disclosure. It never carries a contact. Both routes are served whether or not RFQs
are on, and an unknown RFQ answers `404`.

### Ending one introduction

`DELETE /admin/introductions/{introduction_id}` deletes one RFQ introduction's
contacts now, whatever its window says, through custody's one deletion operation,
and answers `{"introduction_id", "redacted", "redacted_at"}`: whether this request
deleted them, and when they were deleted. A repeat converges. Either party ends its
own introduction with `market rfq introduction end`; after either, both read the
deleted outcome, `410` `introduction_payloads_deleted`.

### Redacting a restored backup

A restored registry database holds every contact its backup held, among them
contacts deleted after the backup was taken, so redact them before the registry
serves it. With the registry stopped, run its image's `registry-migrate` with its
configuration:

1. **Restore** the database and **check it** with `registry-migrate --check`,
   migrating it with `registry-migrate` if it is behind: the redaction runs only on a
   database at the image's head, refusing any other and changing nothing.
2. **Preview.** `registry-migrate --redact-restored-introductions --preview` prints
   what it would redact, discard and close, changing nothing.
3. **Redact.** `registry-migrate --redact-restored-introductions` redacts every
   introduction, discards every held contact and closes every pending response in one
   transaction, printing the counts. It decrypts nothing, so it needs no keyset.
4. **Start** the registry.

## Storefront configuration under Helm

How the VM and bare-metal storefront charts render an agent's configuration is
[`DEPLOYMENT_AND_CONFIG.md`, "Storefront agents: pass-through configuration"](development/DEPLOYMENT_AND_CONFIG.md#storefront-agents-pass-through-configuration).

- **Setting a value to `None`.** A `null` in a values file removes the key rather
  than setting it to `None`. Where the storefront accepts `None` for a setting,
  state it in the storefront's own file, `storefront.toml`, or in the Secret
  overlay, `storefront.secrets.toml`.
- **A refused configuration.** The storefront Deployment uses the `Recreate`
  strategy, so a release whose configuration the storefront refuses at startup
  leaves no running pod. Recover with `helm rollback` to the previous release,
  which restores that release's own values, then correct the values before
  upgrading again.

## Administering a storefront from an operator's machine

An operator administers a VM or bare-metal storefront from their own machine with
its CLI, `market-storefront` or `bare-metal-storefront`, signing with a key of
their own rather than copying the storefront's out of its Secret. How the CLIs
resolve the key is
[storefront publication's configuration, "Administering from an operator's machine"](../openspec/specs/storefront-publication/configuration.md#administering-from-an-operators-machine).

1. **Generate the key**, in a directory only you can write, with the storefront's
   CLI, installed from PyPI as the buyer's is (`uv tool install
   arkhai-vms-storefront`, or `arkhai-bare-metal-storefront`), pinned to your
   storefront's release as [the buyer quickstart](buyer-quickstart.md#1-install)
   pins the buyer's:

   ```bash
   market-storefront administrator create-key \
     --reference secret_file.v1:/srv/operator/arkhai-prod/administrator.key
   ```

   `bare-metal-storefront administrator create-key` is the same command. The key
   is Ed25519. `keyring.v1:<service>/<entry>` generates it into the OS keyring
   instead. The command refuses `environment.v1`, which is read-only, and a
   reference that already holds a key, leaving it unchanged. It prints the key's
   principal and the entry naming it, and nothing secret.
2. **Pin the principal under an administrator subject of its own** in the
   storefront's configuration, and upgrade the release. In the VM chart's values
   it sits in the agent's `config`; in the bare-metal chart's, in `config`:

   ```yaml
   agents:
     bob:
       config:
         Identity:
           administrators:
             alice:
               principals:
                 - {scheme: ed25519, identifier: <the printed principal>}
   ```

   On a VM storefront, whose administrators are durable subjects, a principal
   added under an existing subject is admitted for nothing, and the storefront
   reports it as `never_bound` (step 4). A bare-metal storefront's administrators
   are configuration alone, so a principal under one of its subjects is admitted
   as configured; a subject of its own still keeps each person's key removable on
   its own.
3. **Name the storefront and the key** in `$XDG_CONFIG_HOME/arkhai/storefront.toml`
   on your machine: the storefront's URL, its principal, your key's scheme, and the
   reference to your key.

   ```toml
   base_url = "https://vm.example.com:443"

   [Identity.principal]
   scheme     = "ed25519"
   identifier = "<the storefront's principal>"

   [Administrator]
   scheme = "ed25519"

   [Administrator.credential]
   provider = "secret_file.v1"
   locator  = "/srv/operator/arkhai-prod/administrator.key"
   ```

   `scheme` is the scheme your key signs in: `ed25519` for a key `create-key`
   generated, `eip191` for an EIP-191 administrator key you already hold. A
   reference names where a key is, not what kind it is, so the CLI refuses one
   named without it.

   The storefront's principal is the one its values pin as `Identity.principal`;
   a configuration naming another storefront's is refused with a 421. Keep one
   configuration directory per storefront and select it with `XDG_CONFIG_HOME`:
   `XDG_CONFIG_HOME=~/.config/arkhai-prod market-storefront status`. The loader
   also reads `STOREFRONT_*` variables over the files, so keep none set in the
   shell you administer from.
4. **Verify with `status`**, which prints the storefront's signed system status
   as JSON, every field the storefront reports. A `403` means the storefront does
   not hold your principal as an active administrator. Its `identity.inactive_configured` lists each configured
   principal of a durable subject it holds inactive — a VM storefront's
   administrators and service peers, a bare-metal storefront's service peers:
   `never_bound`, a principal never bound to its subject, such as a second
   person's key under an existing subject, which belongs under a subject of its
   own; `not_active`, one bound and since retired, disabled or past its overlap. A storefront that does not report the list prints `null`
   and a line saying so, which is not an empty list.

Every administrator command then signs with your key: `pool-override`, `deals`,
`publish` and `publish --dry-run`. A seller's commands sign as the storefront and
run only in its pod, so with `[Administrator.credential]` configured they refuse
before sending anything: `publish --abort-all`, `market-storefront escrow claim`
and `escrow refund`, `market-storefront settlement contact redeliver`, and
`bare-metal-storefront redeliver-introduction`. Run them in the pod, as
`kubectl exec deploy/<storefront deployment> -- market-storefront escrow claim …`.
Removing your subject's entry from the values ends your key's admission at the
next start.

## Injected time

Every service reads the time from one source its configuration names: wall time,
the default, or injected time, an instant its administrator sets. A production
deployment never sets injected time; leave each service's time-source setting
unset ([`DEPLOYMENT_AND_CONFIG.md`, "The time source"](development/DEPLOYMENT_AND_CONFIG.md#the-time-source)
names each one). Nothing refuses it, because no service can tell it runs in
production, so check instead:

- **The status says which time a service runs on.** Each service's status carries a
  time section: `{"source": "wall"}`, or `{"source": "injected", "now": <Unix
  seconds>}`. Read it on the storefronts' and the provisioning service's signed
  `GET /api/v1/system/status`, the API-credits service's
  `GET /api/v1/system/status` as `admin`, and the registry's `GET /admin/status`
  with its administrator key.
- **A service with injected time says so at startup.** It logs that its time is
  injected and the instant it starts at; beside an Arkhai payments section with
  `livemode = true` it also logs a warning. Either line in a production log means
  the configuration is wrong: unset the setting and restart.
- **The setting routes exist only under injected time.** On an instance configured
  for it, an administrator moves its time forward with `POST /api/v1/admin/time`
  on a storefront, `POST /api/v1/system/time` on the provisioning service and the
  API-credits service, or `POST /admin/time` on the registry, each taking
  `{"now": <Unix seconds>}` behind the service's administrator authentication. An
  earlier instant is refused `409 time_moves_forward` and an invalid body
  `422 invalid_time`, with nothing changed. A wall-time instance has no such route.

A live service's time is never changed, not even to diagnose or recover: its time
is a claim it signs and exchanges, and moving it would date its records and
evidence falsely, break every signed exchange with counterparties on real time,
and stop none of the payment or dispute authorities' deadlines. Switching a
service's source is a reconfiguration and restart. To diagnose or recover a
deployment, pause its loops and use the explicit operator actions — ending a deal,
terminating or force-releasing a lease, stepping one loop cycle. To reproduce an
incident at a chosen instant, restore its databases into a local or lane stack
configured for injected time and set that stack's time there
([injected time, "No live change"](../openspec/specs/injected-time/architecture.md#no-live-change)).

## Upgrading a deployment

Every stateful service — compute provisioning, the VM, bare-metal and API-credit
storefronts, the API-credit service, and the registry — migrates its database
through its own command before its application starts, and its application
refuses a database its command has not migrated
([`migrations-at-startup.md`, "The command and its phase"](guidance/repository/migrations-at-startup.md#the-command-and-its-phase)
names each command and where it runs). A release can therefore fail to start a
service; it never starts one on a database it does not understand. A release that
retires configuration settings is also cut over to a migrated configuration
(["Migrating settlement and publication configuration"](#migrating-settlement-and-publication-configuration)).

### Supported databases

A database the marketplace v0.3.0 release ran on, or one a later release
migrated, is upgraded in place, whatever releases before v0.3.0 recorded in it.
That covers the databases of compute provisioning, the VM, bare-metal and
API-credit storefronts, the API-credit service, and the registry.

A database from before v0.3.0 is refused as unsupported, naming marketplace 0.3.0
and the migrations it lacks. The command cannot tell an older database of the
service's own from another service's database sharing its history. So first
confirm the database is that service's. Then upgrade it through marketplace 0.3.0,
running that release's service on it, and then to this release.

A database recording none of v0.3.0's migrations, or tables with no ledger, is
refused as not the service's: check that the service is configured with its own
database. Starting fresh is never the remedy for a database that can upgrade.

An image older than the database's last migration refuses it as ahead.

### The procedure

For each service, in its own deployment:

1. **Back up its database.** The backup is the only rollback: a migrated database
   cannot be served by the image it was migrated from.
2. **Preview the upgrade** with the new image's command and `--check`, over the
   backup or the live database, for example
   `compute-provisioning-migrate --check`. It changes nothing, exits 0 only for a
   database already compatible, and lists what the upgrade will do: the pending
   migration IDs, a v0.3.0 baseline to be adopted, or why the database is refused.
   For a baseline to be adopted, it also names the release whose records adoption
   replaces, and lists each record an earlier release wrote that adoption sets
   aside. A database it reports as unsupported will not start under the new
   release. Confirm the database is the service's own, and upgrade it through the
   release the refusal names before deploying, as "Supported databases" says. Back
   up and preview both API-credit databases before deploying either, and deploy
   neither if either is refused.
3. **Deploy.** Under the charts an init container runs the command before the
   application. The API-credit market has no chart: its service's image runs the
   command before the application, and its storefront's does not, so run
   `apicredits-storefront-migrate` before `apicredits-storefront serve`. A v0.3.0
   database is adopted: its v0.3.0 records, and any an earlier release wrote, are
   replaced by the baseline's without running the baselines, and the migrations after
   the baseline are applied. If the migration fails, the application does not start;
   that container's log names the migration that failed, and the migrations before it
   stay applied.
4. **Verify** with `--check`, which now exits 0, and the service's health.
5. **For compute provisioning, pin or adopt its hosts.** The upgrade marks every
   host it holds pending adoption; check system status's
   `hosts_pending_key_adoption`, and pin any host you would rather not adopt on
   first contact, as "What the upgrade from v0.3.0 changes" describes.
6. **Prepare every VM host again with this release's host kit** (`vm-setup.yaml`)
   before the release at which guest convergence retires
   ([the release handbook, "Compatibility to retire"](release-handbook.md#compatibility-to-retire)):
   it installs the guest policy and converges the guests already running.

To roll back, deploy the earlier image over the backup taken in step 1, never
over the migrated database.

### Naming a rule system

A `[[Dispute]]` entry, a storefront's, a buyer's or a registry's recommendation, may
state a `rule_system`, a `dispute_window_seconds` and a `case_hold_max_seconds`
([dispute authority preferences](../openspec/specs/settlement-configuration/configuration.md#dispute-authority-preferences)).
Marketplace 0.5.0 knows none of the three: its registry, storefronts and buyers refuse
an entry stating one, a storefront reading such a recommendation fails to start, and
its buyers refuse an option naming a rule system. So upgrade first, then state them:

1. Upgrade the registry, then every storefront publishing to it and the buyers that
   buy from them, with their configuration as it is. Options stay as they were.
2. Copy the rule system's name from the authority's public description, state it in the
   storefront's entry or the registry's recommendation, and restart what reads it.
3. Run each storefront's `check-mediation` at once (["Payments access"](#payments-access)).

**A storefront holding a deal that names a rule system does not go back to 0.5.0**,
whose reading of the deal's terms refuses the key. Drain those deals first.

**A deal that names no rule system takes the authority's default**, every deal accepted
under 0.5.0 among them. A seller's filing on such a deal is ruled without a person only
where the default holds the mechanical rules; otherwise the authority's operator rules
it. An authority an operator runs is therefore given a default rule system holding the
mechanical rules when it is upgraded to a release with rule systems.

### Rolling back past pool constraints

A storefront or provisioning service of a release without pool constraints holds
a pool whose hint carries a constraint, and refuses any write that keeps one
(`storefront-publication`'s
["Storefront listing shapes and pool overrides"](../openspec/specs/storefront-publication/configuration.md#storefront-listing-shapes-and-pool-overrides)).
Before rolling sites and storefronts back to such a release, remove every
constraint mapping from the pools' hints and from the storefronts' stored
overrides, then roll back both together.

### Migrating settlement and publication configuration

The VM and bare-metal storefronts' and the buyer's `config migrate` rewrite
retired settlement and publication settings; the API-credit storefront has no
migration command, and its operators edit its configuration by hand. What the
settlement migration maps and refuses is `settlement-configuration`'s
["Settlement consumer configuration and cutover"](../openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover)
and
["Alkahest release models"](../openspec/specs/settlement-configuration/configuration.md#alkahest-release-models),
and what the publication migration converts and refuses is
`storefront-publication`'s
["Migrating publication configuration"](../openspec/specs/storefront-publication/configuration.md#migrating-publication-configuration).
For each buyer and storefront configuration overlay, use this production
sequence:

1. Stage the release containing the migration commands without activating the
   new workload.
2. Preview every mounted or generated file. Select a storefront file with the
   root `--config` option; select a buyer overlay through its normal
   `XDG_CONFIG_HOME` mount.

   ```console
   market-storefront --config /path/storefront.toml config migrate \
     --scope settlement --check
   XDG_CONFIG_HOME=/path/to/buyer-overlay market config migrate \
     --scope settlement --check
   ```

3. Resolve every reported conflict and legacy environment-name rename. Then
   create backups and migrate every overlay atomically.

   ```console
   market-storefront --config /path/storefront.toml config migrate \
     --scope settlement --write --backup
   XDG_CONFIG_HOME=/path/to/buyer-overlay market config migrate \
     --scope settlement --write --backup
   ```

   Preview and migrate storefront publication defaults:

   ```console
   market-storefront --config /path/storefront.toml config migrate \
     --scope publication --check
   market-storefront --config /path/storefront.toml config migrate \
     --scope publication --write --backup
   ```

4. Repeat `--check` for every file and render the Helm release.
   Do not proceed if a migration, typed configuration validation, generated
   schema check or image/config schema check fails.
   Validation reaches beyond what `config migrate` reads: rendering applies the
   values schema, and at startup
   the storefront applies its typed validation — refusing, for example, a
   settlement schema version other than its own. Untyped settings are not
   checked key by key.
5. Quiesce publication, negotiation, settlement, and recovery automation.
   Deploy the coordinated marketplace configuration, wheels, image, Secret,
   and ConfigMap set. Keep automation quiesced while every storefront reports
   at least one ready mechanism:

   ```console
   market-storefront --config /path/storefront.toml settlement status --json
   ```

6. Resume automation only after the configured ready mechanisms and blocker
   set match the intended overlay. Before activation or new settlement effects,
   rollback restores each same-directory `.bak` and the previous pinned
   artifacts together. After effects resume, recover forward from accepted
   settlement plans and operation identities; never change mechanism priority
   to redirect an accepted deal.

### What the upgrade from v0.3.0 changes

- **RFQs on the registry.** The registry chart's 0.4.0 and the umbrella chart's 0.8.0
  turn RFQs on by default (`config.rfqsEnabled: true`), so an upgraded release's
  registry needs introduction custody's keyset: add
  `REGISTRY_INTRODUCTION_CUSTODY_KEYSET` to the registry's secret profile, and to the
  API-credit alias's where that instance is enabled, or set
  `config.rfqsEnabled: false` for each registry that is to offer none. A registry with
  RFQs on and no keyset refuses to start, naming the setting ("Switching RFQs on and
  off" above). The registry's database gains the RFQ and custody tables by its own
  migrations.
- **Host connections.** Compute provisioning rewrites every host's `ssh`
  connection stored at version 1 — which v0.3.0 itself wrote, and refuses, so that
  every job dispatched to such a host failed before any playbook ran — to version
  2, and then every connection at version 2 to version 3, with the same address,
  user, port and key and no `host_keys`. A host whose stored fields version 3
  refuses fails the migration naming it, and nothing is rewritten: correct that
  host from the backup's values, or remove it, then upgrade again. After the
  upgrade a host submission must state its connection's `version`, 3; one stating
  none, or another, is refused.
- **Hosts are adopted by their first check.** Every host the migration rewrites
  is marked pending adoption. Its first job, before its recorded start, or its
  first connectivity check connects running nothing and sending no credential,
  records the key the host presents as its pin, and clears the mark; whichever
  adoption commits first wins, and every job then checks against that committed
  pin. What it trusts is the host's first answer after the upgrade, which is
  what the host was trusted with on every contact before it. To trust none, pin
  each host before its first job, by stating its `host_keys` or capturing its
  key ([Capturing and rotating a host key](#capturing-and-rotating-a-host-key));
  either clears the mark, and a capture after an adoption answers
  `host_key_pinned` unless it states `replace`. A host registered after the
  upgrade is never marked, so it is refused until pinned. Adoption retires at a
  stated release ([the release handbook, "Compatibility to retire"](release-handbook.md#compatibility-to-retire));
  a host still pending then is refused until you pin it.
- **VM guests are isolated.** This release's host kit puts every new guest on an
  isolated bridge port under libvirt's `clean-traffic` filter and installs the
  guest policy, so a guest reaches no other guest, only DHCP and DNS on its host,
  and no link-local or private destination unless
  `guest_allowed_private_destinations` lists it; it needs libvirt 6.1,
  virt-install 3.0, and `ebtables`, and refuses a host lacking any. Preparing an
  upgraded host again with it converges every running guest live, naming any it
  could not, and removes the per-port guest rules an earlier release installed
  (the VM IaC README's "Guest network isolation"). Prepare every VM host again
  before guest convergence retires: a guest never converged keeps a port that
  is not isolated until it is torn down.
- **The stalled-teardown grace.** `lease_watchdog_grace_period_seconds` defaults
  to 3600 in the service and both charts, sized for teardowns of expected length:
  a lease still `releasing` past it is marked `release_failed` with
  `teardown_timeout`. A deployment that pinned 300 should raise it, else a
  teardown that succeeds on a job retry, or on a rerun, is timed out first. Raise
  it, and `relay_grant_expiry_grace_seconds` with it, when you raise
  `teardown_rerun_limit`, the job retries (`default_max_retries` and the retry
  backoff) or `ansible_timeout_seconds`, or when your teardowns run long.
- **Teardowns that never started are run again.** A teardown job refused before
  anything acted on its host is run again under a new job, up to
  `teardown_rerun_limit` times (3 by default; 0 disables it), and its lease stays
  `releasing` meanwhile. A lease that reaches `release_failed` with a failure
  saying the teardown's execution never started and how many reruns were spent
  is not helped by retry-release, which re-observes the same spent teardown.
  Its workload is still on the host: read the last teardown job's error (as in
  step 1 of the version-1 steps below), fix its cause, remove from the host what
  the domain's teardown would have removed (step 2), and force-release the
  lease with a `reason` and `evidence` (step 3).
- **A lease timed out while its teardown went on.** A lease marked
  `release_failed` with `teardown_timeout` whose teardown later finished is
  released by one retry-release
  (`POST /api/v1/contract/leases/<reservation>/retry-release`) once its
  fulfillment is torn down; the retry re-observes the same fulfillment and
  begins no second teardown. One retried while a rerun is pending returns to
  `releasing` and waits for it.
- **Leases left `release_failed` on a version-1 host.** The migration repairs the
  host, not a release that already failed on it. A teardown job is run again only
  when its record proves its execution never started, and these jobs finished
  before the service recorded a job's start or finish: v0.3.0 recorded only a
  handle, after spawning the playbook, so nothing on them proves their playbooks
  never ran. Retry-release therefore re-observes the failed job rather than
  running another.
  A teardown that failed this way never ran, so the deal's guest or tenant account
  is still on the host, and a force-release alone would return the capacity while
  that workload still runs. For each provisioning lease `release_failed` at the
  upgrade:
  1. List the service's leases (`GET /api/v1/contract/leases`, with the `admin`
     role) and read the lease's teardown job and its error. A job refused for its
     host's connection version failed before any playbook ran.
  2. Remove from the host what the domain's teardown would have removed: for a VM
     lease the deal's guest and the artifacts and port forwards it created, for a
     bare-metal lease the tenant's account and its working data.
  3. Force-release the lease
     (`POST /api/v1/contract/leases/<reservation>/force-release`) with a `reason`
     and `evidence` saying what you removed and how you checked.

  A create that failed on a version-1 host never ran either, so its compensating
  teardown, which failed the same way, left nothing to remove: check the host
  holds nothing of the deal, then force-release it.
- **Registry listings.** Each storefront's publication pass closes, at every
  configured registry it reaches, an open listing under its own principal and of
  an offering mode it serves that it does not hold open — such as a superseded
  listing an earlier release left open. A listing it holds open, including one
  held while its site is unreachable, is never closed.
- **Registries and storefronts upgrade together.** A registry keeps each
  listing's whole published document with the seller's signed publication,
  validates every publication against its listing schema, and takes a compute
  listing's prices only in its top-level `pricing` object: it refuses a
  storefront that still publishes an asking rate in the listing's capacity
  description, or a rate structure beside `pricing`, naming the field's place in
  `pricing`. A registry of an earlier release keeps only the fields it names, so
  it drops a newer storefront's `pricing`. Upgrade a registry and every
  storefront that publishes to it in the same window, wherever their releases
  are deployed. A listing the registry already holds stays readable from its
  earlier fields, with no seller publication evidence and outside every
  asking-rate filter, until its storefront republishes it. The registry's
  migration cannot be downgraded; roll back from the backup, as for every
  service.
- **Option identifiers.** The option envelope is a forward-only wire boundary: an
  option's identifier is not stable across a release that changes the envelope.
  Buyers re-read listings after such an upgrade; a closed listing at a registry
  keeps its older shape as history, and nothing rewrites it.
- **Open negotiations cross the upgrade one way.** A shape-priced VM listing
  negotiates a basis-point multiplier over its rates rather than an amount, every
  storefront stores that negotiated quantity under a renamed column, and a VM
  storefront pins and prices each negotiation from the rates it last published
  successfully. None of this is read by an earlier image. Before upgrading a VM
  storefront, drain it:
  1. Pause new negotiations (`POST /api/v1/admin/pause`, with the `admin` role).
  2. Let open negotiation threads end — accepted, exited, or expired.
  3. Settle the deals already accepted.
  4. Take the backup (step 1 of the procedure).

  A shape-priced thread left open does not carry across: the upgraded storefront
  refuses its next round or acceptance — `rate_structure_unpublished` until the
  listing's next successful publication records what it published, then
  `rate_structure_changed_reopen` for having no rate pin — and the buyer
  reopens. A shape-priced listing takes no new negotiation until that
  publication has succeeded at every configured registry the listing was
  published to before the upgrade: until then the others may still serve rates
  the storefront did not record, and it refuses as `rate_structure_divergent`.
  Registry convergence resends the listing to a registry whose last publish
  failed; one whose last publish before the upgrade succeeded is sent the
  listing again only when the listing next changes. Roll back only by deploying
  the earlier image over that backup; a deal negotiated after the upgrade
  cannot be carried back.
- **Bare-metal lease bounds.** A bare-metal pool resolving no positive maximum
  lease duration — from its storefront override, its `capacity_bounds.bare_metal`
  hint, or `[pricing].default_max_duration_seconds` — is no longer held as
  `pool_lease_bound_missing`: its listings publish with no relative maximum, and
  each reserved deal is bounded only by the duration its buyer names and the
  pool's `available_until_utc`. To keep a ceiling, set
  `[pricing].default_max_duration_seconds`, the pool's override, or its hint
  before upgrading. The derivation no longer reports that hold.
- **Bare-metal clauses from the pool's `pricing` hint.** A bare-metal storefront
  resolves a listing's settlement clauses as a VM storefront does: its pool's
  override, then the pool's `pricing.gpu.<model>.settlements` hint for the
  machine's GPU model, then the pool's `pricing.settlements`, then
  `[pricing.defaults.gpu.<model>].settlements`, then `[pricing].settlements`,
  each list whole. A pool advertising both VM and bare metal whose `pricing`
  hint states clauses for VM therefore publishes them on its bare-metal
  listings too; give the bare-metal storefront an override for that pool to
  keep its own.
- **Delivery deadlines at the site.** The site reclaims a lease that has no
  activation by its activation deadline ("Leases the storefront has not
  delivered" above), and the upgrade changes what binds it:
  - A lease committed before the upgrade carries no activation deadline and is
    ended only at its end; the manual procedure in that section still covers it.
  - A pool written before the upgrade states no `delivery_deadline_seconds`, so
    from the upgrade it resolves its provider's default, 1800 seconds for a VM
    pool and 7200 for a bare-metal pool, for every new commit ("Pool definitions"
    above). A deal accepted with a longer deadline and committed after the upgrade
    is refused at commit, and its storefront records the seller's failure before
    anything is dispatched. Where a storefront's clauses state a longer deadline,
    give those pools a `delivery_deadline_seconds` at least as long, or `none`,
    before upgrading: an earlier release stores a pool's policy tags as given.
  - Keep each site's clock and its storefront's within the signing skew between
    them, 300 seconds by default, as that section says: a site clock ahead of the
    storefront's reclaims a lease whose start follows its commit that much early.
- **Rate deals whose funding no read confirms, and terminal settlement.** A
  storefront ends a rate deal at its funded instant plus its pool's
  `unconfirmed_funding_seconds` when no payment read confirms that instant ("A deal
  whose funding no read confirms" above), and both compute storefronts end an
  Alkahest deal on its settlement's terminal outcome by one rule:
  - No storefront setting turns the bound on; only a pool states it ("Pool
    definitions" above). A pool stating nothing serves on until a read succeeds,
    as a 0.4.0 storefront does. A site of an earlier release stores and projects
    the tag as given, without validating it.
  - A deal registered before the upgrade carries no bound and serves on, whatever
    its pool states afterwards.
  - An Alkahest deal ends when its settlement worker reports `expired`,
    `reclaimed` or `failed`, at the instant the storefront observes it, as its
    term end at or after the Agreement's end and as funds running out before it,
    both lawful. `collected` and `manual_required` end nothing. A VM storefront
    therefore no longer ends a deal on `manual_required`, nor records a
    terminal-settlement end with its classification pending. An obligation the
    worker leaves `manual_required` waits for an operator, and its deal serves on
    until its term end or until an operator ends its lease at the site ("End a
    lease its storefront cannot service" above). The bare-metal storefront's
    system status counts such obligations as `settlement_manual_required`; the
    VM storefront reports no such count. A bare-metal storefront classifies a
    `failed` before the Agreement's end as funds running out, not as the term
    end.
  - Ends a 0.4.0 storefront recorded on terminal settlement stay as recorded: a
    VM storefront's, with their classification pending, since their cause is the
    worker's reason, not its outcome, and no later evidence resolves them; a
    bare-metal storefront's on an early `failed`, as the term end.
  - A delivery record the upgraded storefront writes carries the deal's bound,
    which an earlier storefront refuses to read, so roll a storefront back only
    over the backup taken before the upgrade (step 1 of the procedure).
- **Storefront tables.** A storefront creates the tables v0.3.0 created only when
  a store first opened, where they are absent, and drops the inventory tables
  v0.3.0 kept frozen, with their rows; inventory is declared at provisioning
  ([`seller-quickstart.md`, "Upgrading from CSV inventory"](seller-quickstart.md#upgrading-from-csv-inventory)).
  A database a release before v0.3.0 built also loses tables nothing has read since
  v0.3.0, with their rows:
  - the bare-metal storefront's `bare_metal_hosted_lifecycle`, each hosted-card
    deal's binding and states;
  - the VM storefront's `derived_compute_listings`, its listing-to-site mappings.
    A database never put through v0.3.0's conversion to the common binding loses
    its only copy of those mappings, which no release since v0.3.0 has read.
- **Introduction contacts are deleted.** The VM and bare-metal storefronts'
  migration redacts every contact a 0.3.0 or 0.4.0 storefront held, which those
  releases stored unencrypted: each introduction is kept as a tombstone under its
  obligation reference, with its reveal time and agreed context, and the plaintext
  table is dropped
  ([`DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup"](development/DEPLOYMENT_AND_CONFIG.md#migrations-at-startup)).
  A start or read of a pre-upgrade introduction answers the deleted outcome, and
  nothing is revealed or delivered again; its obligation stays settled. Both parties
  keep the reveal they received and any copy their sinks delivered. The migration
  compacts the database after its chain, which needs free disk of about the
  database's size.
- **A storefront holding introductions needs a keyset.** A VM storefront with
  contact exchange enabled, or a bare-metal storefront with a `[Settlement.contact]`
  section, enabled or not, refuses to start without `[introduction_custody] keyset`
  in its Secret overlay, naming the setting:
  `the introduction custody keyset [introduction_custody] keyset is not set`. Before
  deploying, make a keyset with Tinkey,
  `tinkey create-keyset --key-template AES256_GCM --out-format json --out keyset.json`,
  state its text in the overlay as `keyset = '''<the JSON>'''` under
  `[introduction_custody]`, and keep a copy where you keep the storefront's other
  secrets: a contact encrypted under a lost keyset cannot be read again. The
  migration needs no keyset, so a release deployed without one has migrated the
  database and does not start; add the keyset to the Secret and restart. Rotating it
  later is
  ["Rotating the keyset"](#rotating-the-keyset).
- **API-credit databases are adopted as a pair.** The API-credit storefront's and
  service's v0.3.0 databases are adopted in place, keeping their keys, grants,
  balances and issued credentials. Back up and preview both before deploying either.
  Start the service first, which migrates its own, and the storefront only once the
  service is healthy:
  - if the service's migration fails, the storefront does not start and its
    database is untouched;
  - if the storefront's migration fails after the service's succeeded, the
    storefront does not start, so no credential is issued against a mixed pair.
    Roll back by running v0.3.0 over both backups.

  The service also gains the site ledger's unique index on a capacity bucket's
  host, which its v0.3.0 release left out.

## Upgrading from marketplace 0.5.0

A deployment under the charts upgrades with its values unchanged; a rule system is
named only once the registry, the storefronts and the buyers are all upgraded
(["Naming a rule system"](#naming-a-rule-system)). Three changes
reach a storefront or provisioning service whose configuration an operator writes
by hand, and each refuses startup until it is made, so make them before the
upgrade: under the charts' `Recreate` strategy a refusal is an outage until the
configuration is fixed.

- **The signing credential is read from a file.** `ARKHAI_IDENTITY_CREDENTIAL` is
  retired: a VM, bare-metal or API-credit storefront, or the provisioning service,
  started with it set refuses to start, naming `credential_file`. Write the
  credential into a file the service's user can read, unset the variable, and name
  the file's path in the service's configuration: `[Identity] credential_file` for
  the VM and bare-metal storefronts, `[identity] credential_file` for the API-credit
  storefront, and `identity.credential_file` in the provisioning service's profile.
  The service reads it once, to build its signer, and refuses to start unless it
  signs as the configured principal, naming the file and the principal. The charts
  mount `identity.credentialSecret` as that file and render its path themselves.
- **The API-credit storefront's administrators are subjects.**
  `[identity.admin_principals]` is retired: a configuration stating it in any layer
  refuses startup, naming `[identity.administrators.<subject>].principals`. Move
  each administrator to a subject of its own, which names its one principal, or
  its old and new principal while both are to be admitted during a key change:

  ```toml
  # refused
  [identity.admin_principals]
  identities = [{ scheme = "eip191", identifier = "0x90f79bf6eb2c4f870365e785982e1f101e93b906" }]

  # instead
  [identity.administrators.storefront]
  principals = [{ scheme = "eip191", identifier = "0x90f79bf6eb2c4f870365e785982e1f101e93b906" }]
  ```

  The old principal of a key change stops being admitted at the first restart
  whose configuration no longer names it.
- **A principal belongs to one administrator subject.** A storefront whose
  configuration names one principal under two `[Identity.administrators.<subject>]`
  subjects refuses to start, naming the principal and both subjects. The VM
  storefront started such a configuration under 0.5.0 when at most one of the
  subjects had bound the principal; remove it from the subject it does not belong
  to. Bare metal refused it under 0.5.0, as more principals than it admitted in all,
  and admits any number of subjects, each with its own one or two principals.

A configured principal that durable state does not hold as active — a second key
added to a VM administrator's existing subject, or a principal left in
configuration after its rotation — is warned about at startup and listed on
the signed status read as `identity.inactive_configured`
([`storefront-publication`'s configuration, "System status"](../openspec/specs/storefront-publication/configuration.md#system-status)).
It never stops startup, and it was never admitted: configuration seeds a subject
once and never adds a principal to it.
