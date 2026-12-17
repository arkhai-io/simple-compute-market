# VM seller quickstart

How to bring up a compute storefront, publish typed settlement options under a
canonical marketplace identity, and provision KVM VMs on your own hosts.

For the buyer side see [`buyer-quickstart.md`](./buyer-quickstart.md).
To run your own listing registry instead of pointing at an existing one,
see [`indexer-quickstart.md`](./indexer-quickstart.md). To expose VMs
through a tunnel relay when your host has no inbound route, see
[`seller-frp-setup.md`](./seller-frp-setup.md). To sell whole-machine
SSH access instead of VM slices, see
[`bare-metal-seller-quickstart.md`](./bare-metal-seller-quickstart.md).
To sell request quota for an OpenAI-compatible vLLM server instead, see the
[`vLLM API-credits cookbook`](./cookbooks/vllm-apicredits-seller.md).

## Supported settlement methods

A VM storefront can publish Arkhai Payments, Alkahest, and contact exchange
options. The first-offer walkthrough uses a dedicated TEST deployment and buyer
profile for contact exchange and one reserved Arkhai Payments rental. Alkahest
uses a separate test-chain configuration. See the
[buyer quickstart](./buyer-quickstart.md#supported-settlement-methods) for the
inputs each mechanism needs.

## Publish on Arkhai Compute

[Request app access](https://compute.arkhai.io/request-access) and select the
seller option. Once you can sign in to [Arkhai Compute](https://app.arkhai.io),
choose **Sell** to request publishing access. Arkhai supplies the dedicated
registry write credential and, for paid offers, the seller account and scoped
service credentials. Store the secrets in your deployment's private overlay.

Use the [signed Arkhai registry directory](https://app.arkhai.io/.well-known/arkhai/registry-directory.json)
to identify the production compute registry and verify its signing principal.
Use that pin when reading the registry's signed descriptor. Keep the write
credential separate from your storefront signing key. The local registry
recipe applies when you operate your own registry.

## Prerequisites

- Have the registry operator approve the seller principal for publication and
  provide the registry URL, its response-signing authority and principal, and a
  write token if that registry requires one. The seller owns the canonical
  signing key and keeps its private credential in the deployment secret store;
  the registry pin is public verification data, not a seller credential.
- The seller operator owns a separate administrator key. Pin the operator’s
  public principal in `[Identity.administrators.operator]`. The provisioning
  administrator also has a separate authority. Keep the exact service-peer
  and registry pins for these configured peers.
- For paid offers, the seller owns the payment-service account and its API key;
  place that key in the payments Secret overlay. A TEST rental uses test-mode
  settlement and test funds, never a live payment account.
- If you offer contact exchange, configure the seller's contact and profile in
  `[Settlement.contact]` and keep the introduction-custody keyset in
  `[introduction_custody]` in the Secret overlay. A contact is revealed only to
  the accepted buyer; it is not a registry credential.
- A canonical public marketplace identity, and a file holding only its signing
  credential, which the stack mounts read-only and the storefront reads once at
  startup; likewise a provisioning authority identity and its credential file.
- A listing registry URL, authority principal pin, and any write-scoped bearer
  token required to publish.
- For Alkahest settlement only: an EVM wallet funded with gas and the accepted
  token, an RPC URL, and the deployed Alkahest address file.
- A KVM-capable host: `grep -Eq "(^|[[:space:]])(vmx|svm)([[:space:]]|$)" /proc/cpuinfo`
  succeeds, `libvirtd` is running, and your ansible user has passwordless
  sudo and is in the `libvirt` group.

## 1. Get the code and build

```bash
git clone https://github.com/arkhai-io/simple-compute-market.git
cd simple-compute-market
make build-seller
```

`build-seller` builds the images you need (`arkhai:storefront`,
`arkhai:bare-metal-storefront`, `arkhai:compute-provisioning`) and the release's
wheels they are built from — ~3 minutes on a warm machine. Build on Linux; macOS hits a known cross-platform
`uv sync` issue. The provisioning image defaults to UID 1000. If the operator
who owns the Ansible key has a different UID, run `make build-seller-for-host`
as that operator in place of `make build-seller`. It builds the provisioning
image with that user's numeric UID and GID.

## 2. Configure

The storefront reads `/etc/arkhai/storefront.toml` inside the container,
which the compose mounts from `./config.seller.toml` (override with
`SELLER_CONFIG_PATH=$PWD/your-path.toml`).

```toml
agent_id = "seller_one"                  # Python identifier; no dashes
port = 8001
base_url = "http://<YOUR_PUBLIC_IP>:8001/"
db_path = "./src/market_storefront/data/storefront/agent.db"
log_file_path = "./logs/seller.log"

[Identity]
# Where compose/seller.yml mounts the credential file; the storefront refuses to
# start unless the credential in it signs as the principal below.
credential_file = "/var/run/secrets/arkhai/storefront-identity/credential"

[Identity.principal]
scheme = "ed25519"
identifier = "<unpadded-base64url-public-key>"

# Pin the operator’s own public principal.
[Identity.administrators.operator]
principals = [{ scheme = "ed25519", identifier = "<operator-public-principal>" }]

[provisioning]
service_url = "http://seller-provisioning:8081"

[capacity.sites]
# Each site the storefront sells from, by stable ID, and its authority's origin.
default = "http://seller-provisioning:8081"

# The one service peer the site is bound to: the provisioning authority's
# public principal. Its responses and callbacks are verified against it.
[Identity.service_peers.provisioning_default]
role = "service"
site_id = "default"
principals = [{ scheme = "ed25519", identifier = "<provisioning-authority-public-key>" }]

[registry]
# The listing registry to publish to (a placeholder: use the URL its operator publishes):
urls = ["https://registry.example.com"]
# Or point at any other listing registry, e.g. a self-hosted one:
# urls = ["http://<REGISTRY_HOST>:8080"]

# Required: one pin per registry URL, keyed by the string in `urls`,
# naming the registry's authority and the principal its responses are signed
# with. A storefront refuses to start with a registry it cannot verify. Replace
# both placeholders with the values the registry's operator publishes, and
# re-key the table if you change `urls`.
[registry.authorities."https://registry.example.com"]
authority  = "<registry-authority>"
principals = [{ scheme = "eip191", identifier = "<registry-principal>" }]

[registry.auth]
# Supply any write token through the deployment Secret overlay. Its key must
# match the registry URL exactly.

[Settlement]
schema_version = 1
priority = ["alkahest.v1"]

[Settlement.alkahest]
enabled = true

[Settlement.alkahest.address_books]
# One entry per chain whose Alkahest contracts are a deployment of your own;
# a chain not listed uses the SDK's built-in addresses.
# base_sepolia = "/path/to/alkahest.json"

[wallet]
# Supply private_key through the deployment Secret overlay. The address is
# derived from it; state one only to check it, since an address naming another
# account leaves Alkahest unready.
# address = "0x<YOUR_SELLER_ADDRESS>"

[chains.base_sepolia]
chain_id = 84532
rpc_url = "https://sepolia.base.org"

[negotiation]
policies = ["has_matching_inventory_guard", "escrow_shape_guard", "bisection"]

[pricing]
# Complete option-construction clauses. Each mechanism has its own asset/rate.
settlements = [
  { mechanism = "alkahest.v1", asset = "0x036CbD53842c5426634e7929541eC2318f3dCF7e", rate = "2", per = "hour", mechanism_input = { chain = "base_sepolia", escrow_kind = "erc20_escrow_obligation_default" } },
]
default_min_price = "2"                 # negotiation floor only
default_max_duration_seconds = 86400
```

The storefront refuses to start, naming each problem, when it cannot publish:
with no registry or a registry without its pin, no enabled settlement mechanism,
or no site, or a site not bound to exactly one service peer.

For payments-only publication, set priority to `["arkhai.payments.v1"]`,
configure `[Settlement.arkhai_payments]`, omit wallet and chains, and publish a
complete clause for each asset and rate you offer:

```toml
[Settlement]
schema_version = 1
priority = ["arkhai.payments.v1"]

[Settlement.arkhai_payments]
enabled = true
service_url = "https://<PAYMENTS_SERVICE>"
service_identity = { scheme = "ed25519", identifier = "<SERVICE_RECEIPT_IDENTITY>" }
fee_bps = 250
livemode = false                         # use true only for a live Payments deployment
# api_key goes in the Secret overlay, storefront.secrets.toml, never here.
# ca_bundle_path = "/path/to/ca-bundle.pem"   # only for a service under a private CA

[pricing]
settlements = [
  { mechanism = "arkhai.payments.v1", asset = "USD/6", rate = "200", per = "hour", mechanism_input = { payee_account = "<YOUR_PAYEE_ACCOUNT>", asset = "USD/6", delivery_deadline_seconds = 1800, dispute_window_seconds = 1296000 } },
]
```

For Arkhai Payments use `USD/6` in both asset fields. `rate` is a decimal
dollar amount. The new scale changes the signed units and preserves the
configured dollar price.

A payments clause must state its `dispute_window_seconds`, and states a
`delivery_deadline_seconds` too, without which a default buyer refuses its
options; "Offering on-demand and spot" below explains both.

These clauses are the storefront-wide terms. A pool's own `pricing` declaration
at its site, and the storefront's per-pool overrides, take precedence over them;
there is no command-level override, because the storefront republishes on its
own and must reach the same terms every cycle.

The receipt-signing identity and fee policy are trusted service configuration.
Dispute authorities are root `[[Dispute]]` preferences followed by the registry's
recommendations (enabled by default for a storefront), not a payments-service
setting; an empty resolved list is reported at startup. See
[dispute authority preferences](../openspec/specs/settlement-configuration/configuration.md#dispute-authority-preferences).
The accepted option fixes its dispute authority for settlement and refunds.
The API key is a secret setting: state it as `[Settlement.arkhai_payments]`
`api_key` in the Secret overlay `storefront.secrets.toml`, never in the public
file and never as a variable the configuration names. A `ca_bundle_path` makes the
payments client, and nothing else in the process, trust a private CA for the
service. Once the storefront runs, use [the Compose helper](#5-bring-it-up).
`seller_compose exec -T seller-storefront market-storefront check-payments --account
<YOUR_PAYEE_ACCOUNT>` reads that account's balance with exactly the client the
storefront builds, and reports the first step that failed (see
[settlement consumer configuration](../openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover)).
A seller holding a `[[DisputeCredential]]` in the same overlay — with its own
`ca_bundle_path` when the authority's certificate chains to a private CA — runs
`seller_compose exec -T seller-storefront market-storefront check-mediation --origin <the authority's origin>` the same
way: one authenticated read at that authority with exactly the credential the
storefront would use.

The full schema is at
[`domains/vms/storefront/src/market_storefront/settings.toml`](../domains/vms/storefront/src/market_storefront/settings.toml).

## 3. Commercial listing input and capacity identity

Capacity declarations are authoritative for what a site sells; a provisioning
Host record is only how the site reaches a machine. The storefront holds no
inventory of its own: it loads trusted `site_resource_pools` and
`site_capacity_buckets` projections from each configured site and derives every
listing from them. A listing names its projected `pool_id`, never a host
identity (`host_id`), an authority URL, an API key, or an internal
capacity-bucket ID.

A listing's commercial terms come from three places, highest first:

- the storefront's own pool override for that site and pool
  (`market-storefront pool-override`), which may state listing shapes,
  settlement clauses, asking rates, `sla`, `max_duration_seconds`, and family
  rates;
- the pool's own `policy_tags`, declared at provisioning: `region`,
  `listing_shapes`, `asking_rates`, `pricing`, and `sla`, which is read only
  when `[pricing].accept_pool_declared_sla` is on;
- the storefront configuration's defaults, such as `[pricing].settlements`.

Region is a physical fact, so only the pool states it; no override does. A
pool that states no region publishes nothing new and leaves the listings it
already published unrefreshed; system status reports it among its site's
`publication_derivation` holds as `pool_region_missing`.
`storefront-publication`'s
["Storefront listing shapes and pool overrides"](../openspec/specs/storefront-publication/configuration.md#storefront-listing-shapes-and-pool-overrides)
describes each term. Capacity admission, physical selection, prepared
execution, and teardown are owned by the selected provisioning site.

### Declaring capacity

VM pools declare provider `vm.ansible`. Provisioning migrations canonicalize
stored `ansible` routing names while preserving pool configuration and existing
fulfillment state. Use `vm.ansible` in mounted pool documents and operator
requests before starting the upgraded service; the old name is not a runtime
alias.

A fresh site starts with pools from the provisioning service's seed: with no
pool document mounted and no pool stored, startup creates `vm-default`
(`vm.ansible`) and `bare-metal-default` (`bare_metal.ansible`), each backed and
delivering and advertising its own mode. They sell nothing until you declare
capacity into them. A VM pool, seeded or your own, may omit `playbook_path`:
its jobs then run the service's `vm_playbook_path`, fixed into each job when it
is prepared. A mounted pool document replaces the seed, and creates its own
pools before host definitions are imported; no pool name, `default` included, is
required. To start a fresh site with other pools while keeping pools
administrable through the API, point `pool_seed_path` at your own pool
document: under compose, mount the file into `seller-provisioning` and set
`PROVISIONING_POOL_SEED_PATH` to its path in an override file. An empty
`pool_seed_path` starts a fresh site with no pool. The seed is applied once, to
a site storing no pool; a site that already holds pools is never seeded. The
operator handbook's ["Pool definitions"](operator-handbook.md#pool-definitions)
covers the pool document and the seed, under Helm too.

A site sells what its capacity declarations say. A declaration names its Resource
Pool, a `capacity` map of the dimensions it sells (`gpu_count`, `vcpu_count`,
`ram_gb`, …), the categorical `attributes` claims match (`gpu_model`, `region`),
and, when it is delivered through a host, that host's `host_id`. A host that no
declaration names is not published, whatever pool it is placed in: registering
or importing a host declares none of its capacity.

There are two ways to declare, and they describe the same declaration:

- `PUT /api/v1/capacity/resources/{resource_id}` for one declaration.
- A capacity-definitions document, submitted with
  `POST /api/v1/capacity/definitions/import` (add `"validate_only": true` to
  preview the changes), or mounted at startup through the chart's
  `definitions.capacity` value:

  ```yaml
  resources:
    - resource_id: compute-kvm1
      pool_id: vm-default
      resource_type: compute.gpu
      host_id: kvm1
      capacity: {gpu_count: 8, vcpu_count: 192, ram_gb: 2048}
      attributes: {gpu_model: H200, region: "California, US"}
  ```

Every entry replaces the whole declaration it names, so restate everything you
want to keep. Declarations a document does not name are left as they are. Every
declared attribute is published to storefronts. The operator handbook's
["Capacity definitions"](operator-handbook.md#capacity-definitions) describes the
document's rules in full.

A host record describes how to reach a machine, never its hardware: editing a
host's entry leaves its declaration as it is. Change the declaration instead.

A machine without GPUs omits `gpu_count` and `gpu_model` from its declaration;
the two are stated together or not at all. Its pool then states the shapes it
sells, such as `listing_shapes: {vm: [{cpu: {count: 8}, memory: {gib: 32}}]}`,
because the VM default generates GPU shapes only: a VM pool that states no
shapes and has enabled members, none declaring GPUs, publishes nothing, and the
storefront's system status names it (`listing_shapes_required`). A stated shape
without GPUs may also land on a GPU host's spare vCPUs and memory.

## 4. Prepare your KVM hosts

The provisioning service creates VMs by running Ansible against your KVM hosts
over SSH, so the stack needs a key that reaches them and a host definitions
document declaring them before it starts.

1. Generate a dedicated SSH keypair outside the checkout and install the
   public key on each KVM host. Use the private key's absolute path for
   `SELLER_SSH_PRIVKEY`.

   ```bash
   seller_key_directory="$HOME/.config/arkhai/seller-provisioning"
   install -d -m 0700 "$seller_key_directory"
   ssh-keygen -t ed25519 -N "" -f "$seller_key_directory/id_ed25519"
   ssh-copy-id -i "$seller_key_directory/id_ed25519.pub" <ansible_user>@<ssh_host>
   chmod 0600 "$seller_key_directory/id_ed25519"
   ```

2. Declare the execution hosts the service registers, in a host definitions
   document, for example `./host-definitions.yaml`:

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
             - ssh-ed25519 <base64 of the host's public key>
   ```

   `host_keys` is the host's pin: its OpenSSH public keys, each its type and
   base64 without a comment, as `/etc/ssh/ssh_host_ed25519_key.pub` on the host
   holds it. Read it from the host's console or your provider, not over the
   network you are protecting. The provisioning service checks the host against
   it before every job and refuses a host presenting another key, or none
   pinned, before the job starts. You may leave `host_keys` out and capture the
   key instead once the service runs: its connectivity check reports the key
   the host presents, and you record it only after comparing its fingerprint
   with the one the host shows you (the operator handbook's
   ["Capturing and rotating a host key"](operator-handbook.md#capturing-and-rotating-a-host-key)).
   Until a host is pinned, no job runs against it.

   The provisioning service reconciles this document at startup whenever it
   changes: edit it and restart the service, and the hosts it names are
   registered or replaced as it states them; a restart with the document
   unchanged leaves alone whatever you have changed through the API. Each entry
   declares its whole host: an omitted `pool_id` unplaces the host, and an
   omitted `enabled` enables it. A host the document does not name is left as it
   is, and the service logs it as not named. `key_path` is the key's path inside
   the container. Compose mounts the external absolute path from
   `SELLER_SSH_PRIVKEY` there. The document never carries a key.
   A document the service cannot apply, such as one naming
   a pool that does not exist, stops the service from starting, naming the
   problem; check a changed document first with `POST
   /api/v1/hosts/definitions/import` and `"validate_only": true`. The operator
   handbook's ["Host definitions"](operator-handbook.md#host-definitions)
   describes the document's rules in full.

   List only execution hosts. `ssh_host` is how the provisioning service
   reaches the host over SSH. If buyers reach that host on a **different**
   address than the provisioner does (e.g. the provisioner is on a
   private/overlay network but the VM port-forwards are exposed on a public IP),
   state `public_host` — that's the address put in the tenant's connection
   details; without it, they fall back to `ssh_host`. The port a VM's buyer is
   given is always that guest's own forwarded or relay port, never the host's: a
   host's `public_port` is a bare-metal tenant's route, and a VM create ignores
   it. Storefront listings reference trusted projected `pool_id`/`resource_id`;
   they do not carry a `host_id`. Work runs only against registered hosts, and
   a host named only in a file the service has not applied is refused at
   dispatch.

   A host entry describes how to reach the machine, not its hardware: neither
   the document, `POST /api/v1/hosts`, nor the INI import creates a capacity
   declaration. Declare each host's capacity yourself, as "Declaring capacity"
   describes, naming the host's `host_id`. A host that existed when its site
   upgraded to declared capacity received a declaration derived from its GPUs
   then (`resource_id` and `host_id` both the host's name, `capacity`
   `{gpu_count: <gpus>}`, `gpu_model` as an attribute, in the host's pool); that
   declaration is an ordinary one, and stays reservable if the code is rolled
   back.

   The Ansible INI inventory is Ansible's own host list, for preparing hosts
   with the IaC playbooks from your own machine; the service does not read it
   at startup, and the provisioning image does not include it:

   ```bash
   cd domains/vms/provisioning/iac/ansible/inventory
   cp provisioning-hosts.example provisioning-hosts.ini
   # edit provisioning-hosts.ini with the same KVM host(s)
   ```

   Relay proxies and other infrastructure you manage with the IaC playbooks go
   in `hosts` in the same directory (`cp hosts.example hosts`). To register
   hosts from an INI file on a running deployment instead, submit it to
   `POST /api/v1/hosts/import`.

   **Upgrading a seller stack whose provisioning service already registers
   hosts.** The service refuses to start while `inventory_path` or
   `inventory_ini` is stated, even empty, and keeps every registered host once
   upgraded: start it once with a document holding `hosts: []`, then turn its
   export into your document. The operator handbook's
   ["Upgrading from an INI inventory"](operator-handbook.md#upgrading-from-an-ini-inventory)
   gives the steps.

3. KVM host prerequisites: ansible user has passwordless sudo
   (`sudo -n true && echo ok`), is in the `libvirt` group, and
   `libvirtd` is running. The playbook handles cloud-init, virt-install,
   and SSH port-forward NAT.

   The host runs libvirt 6.1 or later with the nwfilter driver's
   `clean-traffic` filter, and virt-install 3.0 or later; host preparation
   installs `ebtables`, and refuses a host lacking any of them, naming each,
   since each guest's isolation needs them.

   The host is x86-64 with hardware virtualization (`vmx` or `svm` in its CPU
   flags) and outbound network access. A scratch create uses one pinned, dated
   release of the Ubuntu Noble x86-64 cloud image and checks its SHA-256 before it
   backs any disk, so it refuses another architecture before touching the host, and
   refuses an image file at the pinned path whose digest differs until you remove
   it. The VM IaC README's "Prerequisites" says how to move the pin.

4. Guests on one host are isolated from each other. Each guest's bridge port is
   isolated and libvirt's `clean-traffic` filter holds it to its own addresses;
   on its host a guest reaches only DHCP and DNS, and it reaches no link-local
   address, a cloud's metadata service among them, and no private range
   (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `100.64.0.0/10`): those are
   your networks, your management route and your cloud credentials. Replies to
   a buyer connecting from a private address pass. If guests should reach a
   private destination, such as a package mirror on your LAN, list it when you
   prepare the host:

   ```bash
   ansible-playbook -i <inventory> playbooks/host-kit/vm-setup.yaml \
     -e '{"guest_allowed_private_destinations": ["10.20.0.8"]}'
   ```

   Each entry is an IPv4 address or CIDR block. Preparing a host also converges
   every guest already running on it to an isolated, filtered port without
   interrupting its sessions, and names any guest it could not converge, with
   the reason. The VM IaC README's "Guest network isolation" describes both.

## 5. Bring it up

`compose/seller.yml` bundles the storefront and provisioning services, but it is
topology only: its required public identity values and private signing credential
file paths have no defaults. It also does not mount the storefront
Secret overlay. Keep the Compose inputs for this section in the ignored local
directory `deploy-base-sepolia/`. Point `SELLER_SSH_PRIVKEY` to the private
key outside the checkout, as prepared above. Keep the development identities
under `dev-env/identities/` out of the deployment.

```bash
mkdir -p deploy-base-sepolia
```

Create `deploy-base-sepolia/compose.local.yml` with the read-only mount for the
storefront Secret overlay. The image sets `XDG_CONFIG_HOME=/etc`, and the
storefront reads `/etc/arkhai/storefront.secrets.toml` after its public
`storefront.toml`:

```yaml
services:
  seller-storefront:
    volumes:
      - ${SELLER_SECRET_CONFIG_PATH:?set storefront Secret overlay}:/etc/arkhai/storefront.secrets.toml:ro
```

Create a local Compose interpolation file at
`deploy-base-sepolia/compose.env`. Set every path to an absolute path and use
the exact public principals supplied by the registry and provisioning-site
operators. The Compose file requires both private signer credential files and
all six public identity fields; `config --quiet` will fail if one is missing:

```dotenv
SELLER_CONFIG_PATH=/absolute/path/config.seller.toml
SELLER_SSH_PRIVKEY=/absolute/path/.config/arkhai/seller-provisioning/id_ed25519
SELLER_HOST_DEFINITIONS=/absolute/path/host-definitions.yaml
SELLER_SECRET_CONFIG_PATH=/absolute/path/deploy-base-sepolia/storefront.secrets.toml
SELLER_IDENTITY_CREDENTIAL_FILE=/absolute/path/storefront.credential
SELLER_PROVISIONING_IDENTITY_CREDENTIAL_FILE=/absolute/path/provisioning.credential
SELLER_IDENTITY_SCHEME=<storefront-principal-scheme>
SELLER_IDENTITY_IDENTIFIER=<storefront-principal-identifier>
SELLER_PROVISIONING_IDENTITY_SCHEME=<site-service-principal-scheme>
SELLER_PROVISIONING_IDENTITY_IDENTIFIER=<site-service-principal-identifier>
SELLER_PROVISIONING_ADMIN_IDENTITY_SCHEME=<site-admin-principal-scheme>
SELLER_PROVISIONING_ADMIN_IDENTITY_IDENTIFIER=<site-admin-principal-identifier>
```

The storefront principal in this file must match `[Identity.principal]` in
`config.seller.toml`. The provisioning service principal must match the
configured site's service peer, and the provisioning admin principal must be
the site's authorized administrator. Each signer file holds only that signer’s credential, in unpadded base64url
for Ed25519 or hexadecimal for EIP-191. Keep each file outside the checkout,
mode 0600. Compose mounts the files read-only at the configured
`credential_file` paths. Services refuse `ARKHAI_IDENTITY_CREDENTIAL` in their
environments.
The Secret overlay holds `[introduction_custody] keyset`, the Alkahest wallet
private key, and any registry write token or Arkhai Payments API key this
deployment uses, not public configuration. Create it with mode `0600` and
protect it according to the
[introduction-custody configuration](../openspec/specs/introduction-custody/configuration.md).

Use one Compose helper for the stack. For administrator requests, use the CLI
from the operator’s machine. Set up a distinct operator key and the storefront's
URL and trust pin using
[the operator handbook](operator-handbook.md#administering-a-storefront-from-an-operators-machine).
Set `SELLER_OPERATOR_CONFIG_HOME` to the operator profile’s configuration root.

```bash
seller_compose() {
  docker compose --env-file "$PWD/deploy-base-sepolia/compose.env" \
    --project-directory "$PWD" \
    -f compose/seller.yml \
    -f deploy-base-sepolia/compose.local.yml "$@"
}

seller_storefront() {
  XDG_CONFIG_HOME="${SELLER_OPERATOR_CONFIG_HOME:?set the operator config root}" \
    market-storefront "$@"
}
```

The operator profile names the running storefront. For an override read from
standard input, the operator shell passes `override.json` to the CLI.

Before starting services, render the complete configuration in a clean shell.
This only parses Compose configuration; it does not connect to Docker or start
hosts. `--quiet` avoids printing resolved environment values:

```bash
env -i PATH="$PATH" HOME="$HOME" docker compose \
  --env-file "$PWD/deploy-base-sepolia/compose.env" \
  --project-directory "$PWD" \
  -f compose/seller.yml \
  -f deploy-base-sepolia/compose.local.yml config --quiet
```

Before the first start, check the actual SSH key mount with a one-off
provisioning container. The check prints only numeric UIDs and requires
`appuser` to own and be able to read the mode-0600 file.

```bash
seller_compose run --rm --no-deps -T --entrypoint sh seller-provisioning -ec '
  key=/home/appuser/.ssh/id_ed25519
  app_uid=$(id -u appuser)
  test -f "$key"
  key_uid=$(stat -c %u "$key")
  printf "Provisioning appuser UID %s, SSH key owner UID %s\n" "$app_uid" "$key_uid"
  test "$(id -u)" = "$app_uid"
  test "$app_uid" = "$key_uid"
  test "$(stat -c %a "$key")" = 600
  test -r "$key"
'
```

If the check fails, confirm the mounted source path, file mode, and image
UID with the key owner. Rebuild as described in the build step when the
provisioning UID needs to match the operator, then rerun the check before
starting. Keep the key mode at 0600.

For the introduction-first walkthrough in the next section, configure the
enabled contact mechanism, seller contact, public profile, and contact-exchange
priority in `config.seller.toml` before this first startup. Put the required
`[introduction_custody] keyset` in the storefront Secret overlay before startup
as well. Keep the intended pool out of eligible capacity until the storefront
is paused and its introduction-only override is installed.

```bash
seller_compose up -d
seller_compose logs -f seller-storefront
```

Smoke-test the provisioner's SSH route with the host's pinned key. From the
trusted keys in the host definition, prepare an OpenSSH `known_hosts` file for
the exact `ssh_host` and `ssh_port`. Use `host key-type public-key` at port 22
or `[host]:port key-type public-key` at a nondefault port. Set `host`, `port`,
`login`, and `known_hosts` from that host definition and your prepared file.
The command reads that file into a temporary container file and checks it on
a fresh SSH connection.

```bash
seller_compose exec -T seller-provisioning sh -ec '
  pin=$(mktemp /tmp/scm-guide-known-hosts.XXXXXXXX)
  trap "rm -f -- $pin" EXIT
  cat > "$pin"
  test -s "$pin"
  export ANSIBLE_HOST_KEY_CHECKING=True
  export ANSIBLE_SSH_ARGS="-o ControlMaster=no -o ControlPath=none"
  ansible all -c ssh -i "$1," -u "$2" -e "ansible_port=$3" \
    --private-key /home/appuser/.ssh/id_ed25519 \
    --ssh-common-args="-o StrictHostKeyChecking=yes -o UserKnownHostsFile=$pin -o GlobalKnownHostsFile=/dev/null" \
    -m ansible.builtin.ping
' sh "${host:?set the provisioning SSH host}" "${login:?set the provisioning SSH user}" \
  "${port:?set the provisioning SSH port}" < "${known_hosts:?set the pinned known_hosts file}"
```

`SUCCESS / ping: pong` confirms the provisioning container can reach the pinned
host through SSH and Ansible. VM creation still depends on the host's
KVM/libvirt prerequisites and a settled deal.

The real seller stack above uses SSH and Ansible to provision KVM hosts. The
separate development mock stack can be started with:

```bash
PROVISIONING_MODE=mock docker compose -p simple-market-service \
  -f compose.vms.yml -f compose.vms-local.yml up -d
```

This path proves mock delivery only. It does not exercise the KVM/Ansible
seller stack, a real VM rental, or buyer SSH access. It uses committed
development identities and must never be used on a public network.

Keep the signer files, the provisioning administrator's key, and any Alkahest
wallet private key in their deployment secret stores. Only public principals go into the configuration's identity pins.
The provisioning service's execution settings determine whether a deal's
delivery is mocked or live.

There is no publisher preregistration step. Every publication is signed by the
configured canonical marketplace principal, and the registry creates the
stable publisher subject on its first valid publication.

## 6. Preview and publish

For an existing deployment, follow the operator handbook's
[migration procedure](operator-handbook.md#migrating-settlement-and-publication-configuration)
for separate settlement and publication migrations. Use an installed storefront
CLI and a writable configuration copy for that offline procedure.

The storefront publishes automatically from its trusted site projections. A dry
run does not pause publication or pull newly staged inventory. Use the same
staging sequence for a clean start and after every restart:

1. Start with no capacity eligible for the intended new offer. Before a
   restart, capture existing signed listings and accepted deals by ID; after
   restart, assume publication and projection loops are running again and do
   not expect those existing registry records to disappear.
2. Pause the storefront's lifecycle loops through the authenticated
   `POST /api/v1/admin/lifecycle/pause` operation, then read
   `GET /api/v1/system/status` and confirm the lifecycle loops report paused.
   This is process-local: a restart clears the pause. It does not pause buyer
   negotiations.
3. At the selected provisioning site, stage the intended pool and capacity.
   Read the configured site's `GET /api/v1/capacity/site-resource-pools/version`
   and, when the VM source uses capacity buckets,
   `GET /api/v1/capacity/site-capacity-buckets/version`. Confirm the site ID
   matches this storefront's `[capacity.sites]` entry.
4. While the storefront remains paused, explicitly pull the new projection:

   ```text
   POST /api/v1/admin/capacity/projections/refresh
   ```

   In its response, find the configured site and each relevant family. Require
   `state: loaded`, a revision and digest matching the site's post-change
   version, and a `fetched_at` later than the staging change. A missing,
   mismatched, stale, invalid, unavailable, or not-loaded family is not proof
   of empty inventory: stay paused and resolve it before continuing.
5. Choose the first offer while the loops are still held. For the
   introduction-first walkthrough, install the introduction-only override
   shown in [First offers and buyer discovery](#first-offers-and-buyer-discovery)
   with the `seller_storefront pool-override set` command there before the first
   resume. Do not resume with the pool's general settlement clauses while this
   introduction-only offer is still the intended first listing.
6. Check the effective pool terms before preview. Read the site declaration,
   storefront pricing settings, and the per-pool override. Substitute the
   configured site and pool IDs.

   ```bash
   seller_storefront pool-override get --site default --pool vm-default \
     --mode vm
   ```

   The dry-run report identifies the publication action and source; it does not
   report every settlement term.
7. Preview the next cycle while paused:

   ```bash
   seller_storefront publish --dry-run
   ```

   Confirm the report names the intended candidate and source. Read the
   configured registry and verify that a new candidate has not been published
   while the storefront is paused. On a rerun, capture and compare existing
   signed listings and accepted deals by ID instead of expecting them to be
   absent. If the report omits the intended candidate or source, stay paused.
8. Resume with the authenticated `POST /api/v1/admin/lifecycle/resume`
   operation. Read the signed listing from the intended registry and verify
   its publisher, listing ID, resource, and settlement options. Save the seller
   and listing IDs for safe reruns and retirement.

Do not use `market-storefront publish --abort-all` to retire one listing: it
closes every open seller listing. Publication does not reopen a listing the
seller closed. Inspect readiness without publishing:

```bash
seller_storefront settlement status --json
```

The storefront does not wait for its registry, chain, or site at startup: a
registry it cannot reach marks its system status `degraded`, a chain its Alkahest
probe cannot reach leaves Alkahest unready until a probe reaches it, and a site
it cannot reach holds that site's listings. An Alkahest section that cannot
settle — no trusted oracle for `oracle_gated`, an oracle equal to the seller
wallet, no wallet key, a wallet address naming another account than the key's, an
address book for a chain not under `[Chains]`, no `[Chains]` — leaves Alkahest unready rather
than stopping the storefront; system status's `settlement` names each mechanism's
blockers. `GET /api/v1/system/status` also reports, under `publication_derivation`,
each site's `holds`, `refusals`, and `reports` from the last publication cycle,
each a reason code with the pool it concerns: `pool_region_missing` for a pool
stating no region; `no_settlement_option` for a pool whose configuration rules
out every settlement mechanism its clauses name, whose open listings then close
until an option returns; `settlement_mechanism_unknown` while such a mechanism
only cannot be reached, its open listings held. A site no cycle has derived since
start is absent, and an entry is logged when it first appears and when it clears.

### First offers and buyer discovery

Configure contact exchange with an enabled mechanism, a seller contact for the
selected site, and a named public profile. For a single site named `default`,
add the mechanism to the existing `[Settlement].priority` list and configure
the contact and profile like this:

```toml
[Settlement.contact]
enabled = true

[Settlement.contact.origins.default]
contact_payload = { email = "<SELLER_CONTACT>" }

[Settlement.contact.profiles.default]
channel = "email"
terms = "<PUBLIC_RESPONSE_TERMS>"
```

The existing `[Settlement]` table must include `"contact-exchange.v1"` in its
`priority` list. Put `[introduction_custody] keyset` only in the storefront
Secret overlay, never in `config.seller.toml`. The contact is never published;
the profile's channel and terms are public. See
[contact-exchange configuration](../openspec/specs/contact-exchange-settlement/configuration.md#contact-exchange-contacts)
and [introduction-custody configuration](../openspec/specs/introduction-custody/configuration.md).
Offer the pool by introduction alone while qualifying that path. For example,
save this VM pool override to `override.json` with the configured site and
pool IDs:

```json
{
  "site_id": "default",
  "pool_id": "vm-default",
  "offering_mode": "vm",
  "settlements": [
    {
      "mechanism": "contact-exchange.v1",
      "asset": "introduction",
      "mechanism_input": {"profile": "default"}
    }
  ]
}
```

Apply the override while lifecycle loops are held, before the first resume.

```bash
seller_storefront pool-override set --file /dev/stdin \
  < override.json
```

Then continue the staged preview and signed-readback sequence above. This first offer exchanges
contacts without payment, reservation, or provisioning. After the introduction
path completes, start the reserved TEST follow-on by holding loops again and
staging and refreshing its intended capacity. Use the same dedicated TEST
storefront and buyer profile throughout. Enable Arkhai Payments with the same
TEST service and receipt-signing identity, set `livemode = false`, and add
`arkhai.payments.v1` to `[Settlement].priority` in both configurations. Retain
each already-enabled mechanism in that configuration's priority list. Confirm
that the buyer's TEST payer balance covers the rental. The
[buyer quickstart](./buyer-quickstart.md#2-configure) shows where to bind the
payer account and its credential. Keep existing live and Alkahest deployments
and their accepted deals on their original settlement configuration.

Replace the pool override's contact clause with this one-time Payments clause.
Substitute the approved TEST asset, payee, rate, delivery deadline and minimum
dispute window, and the site and pool IDs you used above:

```json
{
  "site_id": "default",
  "pool_id": "vm-default",
  "offering_mode": "vm",
  "settlements": [
    {
      "mechanism": "arkhai.payments.v1",
      "asset": "USD/6",
      "rate": "200",
      "per": "hour",
      "mechanism_input": {
        "asset": "USD/6",
        "payee_account": "<TEST_PAYEE_ACCOUNT>",
        "delivery_deadline_seconds": 1800,
        "dispute_window_seconds": 1296000
      }
    }
  ]
}
```

Save the updated override to `override.json` and run the same
`seller_storefront pool-override set` command. Check its effective terms
and preview before the next deliberate resume. If a service restart is needed
to change configuration, use the provisioning site's supported capacity
declaration operation to suppress the intended new capacity first, restart,
and immediately repeat the held sequence; do not rely on a prior pause
surviving a restart. Use only TEST funds for one reserved rental. Verify each
offer in the signed registry before inviting a buyer. A buyer can discover and
inspect them with the configured registry client:

```bash
market listing list --resource 'gpu_model=H200 gpu_count>=1'
market listing show <listing_id>
```

For the introduction offer, the buyer requests the advertised rateless option.

```bash
market request-introduction '<LISTING_ID>' --option-id '<INTRODUCTION_OPTION_ID>'
```

Confirm the result is `agreed` and retain the returned `run_id`. Use the same
buyer profile and an approved TEST contact to complete the exchange.

```bash
market settlement contact introduce --run-id '<INTRODUCTION_RUN_ID>' \
  --contact 'email=<APPROVED_TEST_BUYER_EMAIL>'
```

Verify that `counterparty_contact` matches the seller contact configured for
the listing's site. Keep contact values in the restricted rehearsal record.
These steps charge nothing and provision no capacity.

For the reserved TEST offer, negotiate against the exact signed listing on the
approved registry:

```bash
market negotiate \
  --listing-id '<TEST_LISTING_ID>' \
  --registry-urls '<APPROVED_TEST_REGISTRY_URL>' \
  --settlement 'mechanism=arkhai.payments.v1 arkhai_payments.billing_kind=total arkhai_payments.payee_account=<TEST_PAYEE_ACCOUNT>' \
  --duration-hours 1
```

Record the buyer run ID and inspect it before starting payment:

```bash
market logs show '<ACCEPTED_TEST_RUN_ID>'
```

Verify the accepted run pins the expected listing ID, seller, Arkhai Payments
option, TEST asset, agreed total, and duration. Then settle that exact run:

```bash
market settle --from '<ACCEPTED_TEST_RUN_ID>' --settlement-timeout 1800
```

The rental draws from the buyer's Arkhai Payments TEST balance. Use the VM
connection details returned by the authenticated settlement command. See the
[buyer quickstart](buyer-quickstart.md) for identity setup and purchase options,
including the separate Base Sepolia example for Alkahest. Keep the original seller, pool, and
offer identities for retries; after a timeout, read the buyer run log or the
authoritative registry before repeating an operation.

After an accepted deal, use the signed deal and provisioning records to confirm
the expected reservation and delivery. A published listing or a successful
Ansible ping alone is not evidence that a rental completed.

### Restart and targeted retirement

After restarting either service, assume lifecycle loops resumed. Read and
record existing signed listings and accepted deals by ID; a restart does not
mean existing registry records should be absent. Repeat the pause, site-version
check, projection refresh, effective-terms check, and preview sequence before
exposing changed supply. Require a not-yet-published candidate to remain absent
while paused, but compare an already published listing with its captured signed
record. Deliberately resume and verify the intended signed listing. Capture the
exact seller and listing IDs from the signed registry read-back. To retire one
offer, call the authenticated seller
`POST /api/v1/listings/{listing_id}/close` operation for that captured ID, then
run `market listing show <listing_id>` against the configured registry and
confirm its authoritative state is closed. Re-read the seller's other listings
and existing deal records; confirm they remain unchanged. After a timeout,
perform these reads before deciding whether to retry the same close request.

## Offering on-demand and spot

A storefront settling in Arkhai payments can also sell VMs by the period: an
on-demand option, which runs until an effective stop is recorded by the payment
authority or its agreed term ends, and a spot option, which the seller may also
stop after a notice. Both are paid period by period from the buyer's prepaid payments balance,
up to the agreed term. A seller does not infer a stop from a balance; recurring
service follows verified payment-authority observations. A pool may optionally
set `unconfirmed_funding_seconds` to bound service past the last verified funded
instant when no verified read confirms further funding or a stop. When the
storefront resolves the pool's value as omitted or `none`, the bound is absent;
no default is inferred. The storefront reads the bound from the deal's
pool at first registration. If that projection cannot yet be read, it retries
each servicing cycle; once resolved, the bound stays with the deal. See the
operator handbook's [Pool definitions](operator-handbook.md#pool-definitions) and
[Serving rate deals](operator-handbook.md#serving-rate-deals) for configuration and
handling. The VM
storefront chart's production example,
[`helm/charts/storefront/examples/production-values.yaml`](../helm/charts/storefront/examples/production-values.yaml),
offers both. Under Compose, add these tables to the payments-only configuration
above, in place of its `[pricing]` table:

```toml
[Settlement.rate_servicing.arkhai_payments]
treatments = ["charged", "returned"]
setup = false

[pricing]
default_max_duration_seconds = 86400     # the longest deal: a day

# On-demand: USD 1.00 an hour, paid by the hour.
[[pricing.settlements]]
mechanism = "arkhai.payments.v1"
asset = "USD/6"
rate = "1.00"
per = "hour"
recurring = { period = "PT1H", reserve_ahead_seconds = 3600 }

[pricing.settlements.mechanism_input]
payee_account = "<YOUR_PAYEE_ACCOUNT>"
asset = "USD/6"
approval_window = "PT10M"
delivery_deadline_seconds = 1800
dispute_window_seconds = 1296000

# Spot: the same, and the seller may stop two minutes after its notice.
[[pricing.settlements]]
mechanism = "arkhai.payments.v1"
asset = "USD/6"
rate = "1.00"
per = "hour"
recurring = { period = "PT1H", reserve_ahead_seconds = 3600, payee_notice_seconds = 120 }

[pricing.settlements.mechanism_input]
payee_account = "<YOUR_PAYEE_ACCOUNT>"
asset = "USD/6"
approval_window = "PT10M"
delivery_deadline_seconds = 1800
dispute_window_seconds = 1296000
```

- **The declaration.** `[Settlement.rate_servicing.arkhai_payments]` names the
  partial-period treatments the storefront services: `charged`, the buyer's stop
  paying for the period it started, and `returned`, a seller's stop and the term end
  returning the period in progress, which are the treatments the shipped presets
  price. `setup = false` offers no setup charge beside the rate. Without the table no
  recurring option publishes
  ([settlement consumer configuration](../openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover)).
- **The term.** A recurring option needs a finite term: `default_max_duration_seconds`,
  or a pool override's `max_duration_seconds`, bounds the longest deal, which
  must leave room for the approval window, the delivery deadline and a whole period.
  With no bound, every recurring clause is refused (`recurring_horizon_unbounded`).
- **The clauses.** `recurring` makes a clause recurring: `period` is the billing
  period, `reserve_ahead_seconds` how far ahead the buyer's balance is reserved, and
  `payee_notice_seconds`, the seller's notice, makes the option spot. An on-demand
  option carries a premature-stop penalty, which a default buyer requires: the price
  of `[pricing].default_premature_stop_penalty_periods` periods (24 unless stated),
  or the clause's own `recurring.premature_stop_penalty` in the asset's minor units.
  It is collectible only from earnings of yours the payments service still holds.
- **The delivery deadline.** `delivery_deadline_seconds` in the payments clause is
  the deadline an option promises: the VM is active within it after the buyer's
  approval, or the agreed start if later. Your site's pool resolves a delivery
  deadline of its own, the limit the site sets for itself, and publication caps the
  clause's value at it: a clause above the pool's publishes the pool's, reported in
  the derivation log as `delivery_deadline_capped_by_pool`, and a clause stating none
  publishes the pool's. A pool stating `none` publishes the clause's value alone, and
  an option with neither promises none, which a default buyer refuses. How a pool
  states its deadline, and the providers' defaults, are the operator handbook's
  ["Pool definitions"](operator-handbook.md#pool-definitions). The storefront
  enforces the deadline: a deal not delivered by then is recorded as the seller's
  non-delivery and filed with the deal's dispute authority, and its lease ended. The
  site enforces the deadline the deal accepted as well, from its own commit: a lease
  never activated by then is reclaimed and its capacity freed, even while the
  storefront is not running
  ([operator handbook, "Leases the storefront has not delivered"](operator-handbook.md#leases-the-storefront-has-not-delivered)).
  A lease activated before its deadline keeps its capacity, while the storefront is
  not servicing its deal, until the operator ends it or the term ends
  ([operator handbook, "Serving rate deals"](operator-handbook.md#serving-rate-deals)).
- **The dispute window.** `dispute_window_seconds` must cover the delivery deadline
  the option publishes plus the minimum dispute window the option's dispute authority
  advertises (`minimum_dispute_window_seconds`); publication refuses an option short
  of it, that option alone (`dispute_window_before_delivery_deadline`). A clause
  stating no deadline publishes its pool's, so size its window for that value. The
  example's fifteen days cover its half-hour deadline beside a fourteen-day minimum.
- **Payout.** A part's earnings stay held at the payments service until the part's
  stop plus the dispute window, and the service pays them out a fixed delay after
  that release: 7 days in live mode, by the payments service's own documentation.
  A deal stopped today is paid out, at the earliest, the dispute window plus those
  7 days from now; a case filed in the window holds the money it protects longer.
- **A spot seller's stop.** `seller_storefront deals preempt <negotiation-id> --operation-key <key>
 ` submits the seller's notice at the payment authority, which
  stops the deal once the notice has run.
- **A buyer's stop.** The buyer runs `market end --from <run_id>`; billing stops
  at the payment authority under the agreed notice, and service continues until
  the stop takes effect. A spot seller uses the preemption command above.
- **Withdrawal.** Remove the `[Settlement.rate_servicing.arkhai_payments]` table, or
  empty its `treatments`, and restart the storefront, which reads the declaration
  when it starts. It then publishes no recurring option, refusing each recurring
  clause `rate_servicing_undeclared`, and a buyer's earlier selection of one is
  refused before acceptance; a deal already under way keeps being serviced to its
  end. `seller_storefront publish --dry-run` shows what the next cycle would do to
  your open listings.

## Upgrading from CSV inventory

A storefront reads inventory only from its sites' provisioning services; it
holds no inventory of its own, and no setting replaces the retired resource CSV
(`resources_csv_path`, `resources_csv_inline`), its pricing templates
(`[escrow_templates]`), or `capacity.use_site_projection_for_listings`. Remove
them from every storefront configuration file, and the chart's
`secret.resourcesCsvInline` value: the chart refuses to render with any of them,
and `market-storefront config set` refuses to write them. A storefront that
still states them starts, finds no pools, and publishes nothing.

Declare at provisioning what such a CSV described:

1. **Hosts and capacity.** Register each host with the provisioning service, in
   its host definitions document or through the host API, and declare what it
   sells as capacity, as "Declaring capacity" above describes. A CSV row's
   `attribute.vm_host` names the host, and its `value` and
   `attribute.vcpu_count`, `ram_gb`, and `disk_gb` become the declaration's
   `capacity`.
2. **Pools and their terms.** Put each resource in a pool, and declare the
   pool's `region` in its `policy_tags`, with its `listing_shapes` and
   `asking_rates` where you state them. Region can only be declared there, and
   a pool without it is held until it states one. A pool's `sla` hint is read
   only by a storefront with `[pricing].accept_pool_declared_sla` on; otherwise
   state the SLA as an override term.
3. **Storefront terms.** State, with `seller_storefront pool-override set`, any
   pool term the storefront itself supplies. A per-row `accepted_escrows` value
   has no equivalent; state the clauses it priced as a `settlements` clause list
   in the override or in `[pricing].settlements`.

The storefront's database keeps none of the tables a storefront-held inventory
lived in: the migration after its v0.3.0 baseline drops them
([operator handbook, "Upgrading a deployment"](operator-handbook.md#upgrading-a-deployment)).

## Common pitfalls

- **Don't restart without pinning `onchain_agent_id`** — every fresh
  start that finds an empty pin re-registers (gas cost).
- **`[registry.auth]` keys must match `[registry] urls` exactly** —
  scheme, host, port, no trailing slash.
- **The storefront CLI receives an administrator refusal.** Check that the
  operator's principal matches an active administrator subject in
  `[Identity.administrators]`. Check the site's configured storefront
  principal and the storefront's site service-peer pin when reservation,
  scheduling, result, or teardown requests fail authentication. The site
  enforces lease expiry.
- **A globally paused storefront rejects every new negotiation with
  `503 {"reason":"global"}`.** Global pause is durably persisted and separate
  from per-listing pause. Resume it through the authenticated
  `POST /api/v1/admin/resume` endpoint before accepting buyers.
- **A site whose projection never loads publishes nothing.** The storefront
  derives listings only from its sites' projections; check `site_projections`
  in `GET /api/v1/system/status` before looking for missing inventory.
- **Do not publish a `host_id`.** Listings use trusted projected `pool_id` or
  `resource_id`; physical host selection is provisioning-owned. The admin
  settle evaluate endpoint validates canonical schedule/begin requests without
  reserving or probing a host.
- **When co-selling VM slices and bare metal, configure one stable physical
  host identity in authoritative provisioning inventory.** Domain projections
  preserve that identity so the site ledger prevents cross-mode double selling.
- **`agent_id` must be a Python identifier** — no dashes.
- **A healthy storefront with no listing.** Check `site_projections`, then
  `publication_derivation` in system status. Confirm the configured site and
  pool are eligible, projection generations are current, and effective terms
  admit the offer.
- **A listing appears in the wrong registry.** Compare the active
  `[registry].urls` and authority pins with the registry used for signed
  read-back; do not infer publication from storefront health.
- **Resource and offer regions differ.** The pool's declared region is the
  listing's region. Correct the pool or its intended offer before previewing.
- **A recurring option is absent.** Confirm
  `[Settlement.rate_servicing.arkhai_payments]` declares servicing for its
  treatments and that the recurring offer's effective terms are valid.
- **The rental window is too short.** Its maximum duration must leave room for
  approval, delivery, and the applicable whole billing period; increase the
  intended bound or choose a shorter approval/delivery promise before
  publishing.
