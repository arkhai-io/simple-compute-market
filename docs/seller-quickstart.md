# VM seller quickstart

How to deploy a compute storefront and its provisioning service to a Kubernetes
cluster through their Helm charts, publish typed settlement options under a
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

A VM storefront publishes Alkahest settlement options. See the
[`buyer quickstart`](./buyer-quickstart.md#supported-settlement-methods) for
buyer-side escrow requirements.

## Prerequisites

- A Kubernetes cluster with a default StorageClass, whose pods can reach your KVM
  hosts over SSH, with `kubectl` and `helm` selecting it, and Docker to build the
  images.
- A listing registry's URL, its authority and the principal it signs with, and any
  write-scoped bearer token it requires to publish.
- For Alkahest settlement only: an EVM wallet funded with gas and the accepted
  token, and an RPC URL.
- A KVM-capable host: `egrep -c "(vmx|svm)" /proc/cpuinfo > 0`, `libvirtd`
  running, your ansible user has passwordless sudo and is in the `libvirt`
  group.

Every `make` command below runs from the root of a checkout of this repository.

## 1. Build the images

```bash
make build-seller
```

`build-seller` builds the images you need (`arkhai:storefront`,
`arkhai:bare-metal-storefront`, `arkhai:compute-provisioning`) and the release's
wheels they are built from — ~3 minutes on a warm machine. Build on Linux; macOS
hits a known cross-platform `uv sync` issue.

A local cluster sharing your Docker engine runs those images as they are. For any
other, push them to an image registry the cluster pulls from, keeping their names
under your repository's (`<repository>/arkhai:storefront`), and state that
repository in each chart's values below: `image.repository` for the storefront,
`server.image.repository` for provisioning. A release you keep pins each image by
`digest` beside it.

## 2. Configure

Each service takes its public settings from its chart's values and its secrets from
Kubernetes Secrets you create; no secret goes in a values file. Keep your values
files, secret files and keys in a directory outside the checkout, `~/compute-seller`
here, which the commands below take as `DIR`, and deploy into a namespace of its own:

```bash
mkdir -m 700 ~/compute-seller
kubectl create namespace compute-seller
kubectl config set-context --current --namespace compute-seller
```

The commands act on your current context, or on the one you give as
`HELM_CONTEXT=<context>`.

### Identities

The storefront and the provisioning service each sign as a marketplace principal of
their own, and you administer both with a key of yours. Install the storefront's CLI
as the operator handbook's
["Administering a storefront from an operator's machine"](operator-handbook.md#administering-a-storefront-from-an-operators-machine)
does, and generate the three:

```bash
make seller-keys DIR=~/compute-seller
```

It writes `storefront.credential`, `provisioning.credential` and
`administrator.credential` into `~/compute-seller/keys`, which only you can read. The
storefront's CLI generates each, an Ed25519 key in the form a service's credential
file holds, and prints the principal to state in the values below; its advice to pin
the principal as an administrator's applies to yours alone. Beside them it writes
`id_ed25519` and `id_ed25519.pub`, the SSH key the provisioning service reaches your
hosts with (section 4). A key that exists is kept.

Each service reads its credential file once at startup and refuses to start when it
is missing or signs as another principal than its values state.

### Secrets

The storefront's secret settings are one TOML file, `storefront.secrets.toml`, in the
same directory:

```toml
[Wallet]
private_key = "0x<YOUR_SELLER_WALLET_KEY>"   # Alkahest settlement only

[registry.auth]
# The registry's write token, keyed by its URL exactly as `registry.urls` states it.
"https://registry.example.com" = "<write token>"
```

The provisioning service's are one YAML file, `config-provisioning-secrets.yml`,
which you need only once you have one to state, such as the `ssh_decryption_key` that
protects a host key registered through its API.

```bash
make seller-secrets DIR=~/compute-seller NAMESPACE=compute-seller
```

It creates five Secrets, whose names the values below state:

| Secret | Key | From |
|---|---|---|
| `storefront-identity` | `credential` | `keys/storefront.credential` |
| `storefront-runtime` | `storefront.secrets.toml` | `storefront.secrets.toml` |
| `provisioning-identity` | `credential` | `keys/provisioning.credential` |
| `provisioning-runtime` | `config-provisioning-secrets.yml` | `config-provisioning-secrets.yml`, or `{}` without one |
| `provisioning-ssh` | `id_ed25519` | `keys/id_ed25519` |

A Secret that exists is kept. To replace one, `kubectl delete secret <name>` and run
the command again.

### The storefront's values

`storefront-values.yaml`, for the chart
[`helm/charts/storefront`](../helm/charts/storefront/values.yaml), holds one seller
agent. Its `config` is the storefront's own configuration, in its own key names,
which the chart passes through
([`DEPLOYMENT_AND_CONFIG.md`, "Storefront agents: pass-through configuration"](development/DEPLOYMENT_AND_CONFIG.md#storefront-agents-pass-through-configuration)):

```yaml
global:
  # The provisioning service's release, deployed in section 5, from which the
  # chart derives the storefront's provisioning URL and its `default` site.
  provisioning:
    host: vm-provisioning
    port: 8081
  provisioningIdentity: &provisioning
    scheme: ed25519
    identifier: <provisioning principal>

zerotierEnabled: false

agents:
  seller:
    port: 8001
    component: seller
    identity:
      credentialSecret:
        name: storefront-identity
        key: credential
    secret:
      secretName: storefront-runtime
      configKey: storefront.secrets.toml
    config:
      agent_id: seller_one                 # a Python identifier; no dashes
      # The origin buyers reach the storefront at, its port stated.
      base_url: http://<YOUR_PUBLIC_HOST>:8001
      storefront_domains:
        - contribution: vms
          offering_mode: vm
          domain_identity: compute.v1
          contract_version: "1.0"
      Identity:
        principal:
          scheme: ed25519
          identifier: <storefront principal>
        administrators:
          operator:
            principals:
              - scheme: ed25519
                identifier: <administrator principal>
        # The one service peer the `default` site is bound to: the provisioning
        # service's principal, which its responses and callbacks are verified
        # against.
        service_peers:
          provisioning_default:
            role: service
            site_id: default
            principals: [*provisioning]
      # The listing registry to publish to, and one pin per URL, keyed by the
      # string in `urls`: the registry's authority and the principal its
      # responses are signed with, which its operator publishes.
      registry:
        urls:
          - https://registry.example.com
        authorities:
          https://registry.example.com:
            authority: <registry authority>
            principals:
              - scheme: ed25519
                identifier: <registry principal>
      Settlement:
        schema_version: 1
        priority: [alkahest.v1]
        alkahest:
          enabled: true
      Chains:
        base_sepolia:
          chain_id: 84532
          rpc_url: https://sepolia.base.org
      negotiation:
        policies: [has_matching_inventory_guard, escrow_shape_guard, bisection]
      pricing:
        # Complete option-construction clauses. Each mechanism has its own asset
        # and rate.
        settlements:
          - mechanism: alkahest.v1
            asset: "0x036CbD53842c5426634e7929541eC2318f3dCF7e"
            rate: "2"
            per: hour
            mechanism_input:
              chain: base_sepolia
              escrow_kind: erc20_escrow_obligation_default
        default_min_price: "2"               # negotiation floor only
        default_max_duration_seconds: 86400
```

A chain whose Alkahest contracts are a deployment of your own, not one of the
SDK's built-in ones, needs its address book: put the file in a ConfigMap under the
key `alkahest_addresses.json`, state the ConfigMap as the agent's
`alkahestAddressBook.configMapName`, and state the mounted file,
`/etc/arkhai/alkahest/alkahest_addresses.json`, in
`Settlement.alkahest.address_books`, keyed by the chain. The seller's address is the
wallet key's.

The storefront refuses to start, naming each problem, when it cannot publish:
with no registry or a registry without its pin, no enabled settlement mechanism,
or no site, or a site not bound to exactly one service peer. It refuses, too, a
configuration naming no `storefront_domains`.

For payments-only publication, replace `Settlement` and `pricing`, omit `Chains`
and the overlay's `[Wallet]`, and publish a complete clause for each asset and rate
you offer:

```yaml
      Settlement:
        schema_version: 1
        priority: [arkhai.payments.v1]
        arkhai_payments:
          enabled: true
          service_url: https://<PAYMENTS_SERVICE>
          service_identity:
            scheme: ed25519
            identifier: <SERVICE_RECEIPT_IDENTITY>
          fee_bps: 250
          livemode: true                   # false against the public test-mode service
      pricing:
        settlements:
          - mechanism: arkhai.payments.v1
            asset: USD/2
            rate: "200"
            per: hour
            mechanism_input:
              payee_account: "<YOUR_PAYEE_ACCOUNT>"
              asset: USD/2
              delivery_deadline_seconds: 1800
              dispute_window_seconds: 1296000
        default_max_duration_seconds: 86400
```

A payments clause must state its `dispute_window_seconds`, and states a
`delivery_deadline_seconds` too, without which a default buyer refuses its
options; "Offering on-demand and spot" below explains both.

These clauses are the storefront-wide terms. A pool's own `pricing` declaration
at its site, and the storefront's per-pool overrides, take precedence over them;
there is no command-level override, because the storefront republishes on its
own and must reach the same terms every cycle.

The receipt-signing identity and fee policy are trusted service configuration.
Dispute authorities are root `Dispute` preferences followed by the registry's
recommendations (enabled by default for a storefront), not a payments-service
setting; an empty resolved list is reported at startup. See
[dispute authority preferences](../openspec/specs/settlement-configuration/configuration.md#dispute-authority-preferences).
The accepted option fixes its dispute authority for settlement and refunds.
The API key is a secret setting: state it as `[Settlement.arkhai_payments]`
`api_key` in `storefront.secrets.toml`, never in the values and never as a variable
the configuration names. For a payments service whose certificate chains to a
private CA, put the bundle in a ConfigMap and state its name and key as the agent's
`caBundle.configMapName` and `caBundle.key`:
the payments client, and nothing else in the process, trusts it. Once the storefront
runs, `kubectl exec deploy/vm-storefront-seller -- market-storefront check-payments
--account <YOUR_PAYEE_ACCOUNT>` reads that account's balance with exactly the client
the storefront builds, and reports the first step that failed (see
[settlement consumer configuration](../openspec/specs/settlement-configuration/configuration.md#settlement-consumer-configuration-and-cutover)).
A seller holding a `[[DisputeCredential]]` in the same overlay runs
`market-storefront check-mediation --origin <the authority's origin>` the same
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
administrable through the API, give the chart your own seed document through
`configFiles` and name it in `config.pool_seed_path`. An empty
`pool_seed_path` starts a fresh site with no pool. The seed is applied once, to
a site storing no pool; a site that already holds pools is never seeded. The
operator handbook's ["Pool definitions"](operator-handbook.md#pool-definitions)
covers the pool document and the seed.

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
over SSH, so its release needs a Secret holding a key that reaches them and a host
definitions document declaring them.

1. Install the public key section 2 generated on each host. The provisioning
   container reaches the hosts with its private key, which the chart mounts from
   the Secret `provisioning-ssh` at `/home/appuser/.ssh/id_ed25519`:

   ```bash
   ssh-copy-id -i ~/compute-seller/keys/id_ed25519 <ansible_user>@<ssh_host>
   ```

2. Declare the execution hosts the service registers, in a host definitions
   document, the provisioning chart's `definitions.hosts` value in section 5:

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
   changes: edit the value and upgrade the release, and the hosts it names are
   registered or replaced as it states them; a restart with the document
   unchanged leaves alone whatever you have changed through the API. Each entry
   declares its whole host: an omitted `pool_id` unplaces the host, and an
   omitted `enabled` enables it. A host the document does not name is left as it
   is, and the service logs it as not named. `key_path` is the key's path inside
   the container, where the chart mounts the Secret, and the document
   never carries a key. A document the service cannot apply, such as one naming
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

   **Upgrading a seller whose provisioning service already registers
   hosts.** The service refuses to start while `inventory_path` or
   `inventory_ini` is stated, even empty, and keeps every registered host once
   upgraded: upgrade it with no host document, then turn its export into your
   document. The operator handbook's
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

4. **Before running preparation on a host that has been in use**, verify
   independently that no guest, live session or delivery obligation on it would be
   interrupted: preparation reboots the host, and no relay read can prove that
   safe.

   Guests on one host are isolated from each other. Each guest's bridge port is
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
   every guest already running on it to an isolated, filtered port, and names any
   guest it could not converge, with the reason. Isolating a guest interrupts no
   session, but preparation reboots the host at its end, which stops every guest
   and cuts every session. The VM IaC README's "Guest network isolation" describes
   both.

5. A host whose VMs buyers reach through your [relay](seller-frp-setup.md) is
   prepared for that relay before its first grant: a grant only checks the
   host's tunnel client, `frpc-buyers`, and fails on a host that is not
   prepared, naming what differs. Keep the relay's address, port and token in an
   owner-readable variables file and prepare the host with it:

   ```bash
   ansible-playbook -i <inventory> playbooks/host-kit/vm-setup.yaml \
     -e @<owner-readable-relay-vars.yml> --limit kvm1
   ```

   The file states `frp_server_addr`, `frp_server_port` and `frp_auth_token`.
   This runs the whole of host preparation again and reboots the host at its
   end. Each preparation applies
   only its own run's variables, and one left out takes its default, so pass
   every variable you gave the earlier preparation, such as `gpu_passthrough` or
   step 4's `guest_allowed_private_destinations`, or keep them in your
   inventory. Once the host is back from the reboot, check its client with
   [`relay-client-check.yaml`](../provisioning/compute/iac/README.md#checking-hosts-without-changing-them).
   To prepare a host that already serves buyers, follow
   [seller relay setup, "Preparing hosts after a change"](seller-frp-setup.md#preparing-hosts-after-a-change),
   which disables it first.
   Leave `frp_platform`, `frp_archives` and `frp_version` out of it and of your
   inventory; preparation installs the pinned binary for the host's
   architecture.

   | Claim | Host preparation | A buyer's SSH through an admitted proxy |
   |---|---|---|
   | The client binary matches its pin | proves it | |
   | `frpc-buyers` stays running, answers its admin API, and has logged in to the relay | proves it | |
   | The relay admits a lease's grant and registers its proxy | | proves it |
   | A buyer reaches a guest through the relay and authenticates | | proves it |

   Preparation never enables a host. Keep a host disabled where preparation
   cannot show it ready, and enable it yourself once a controlled provisioning
   journey has ended in an SSH connection through the relay. Changing the client
   on a host already prepared cuts its buyers' sessions, so preparation refuses
   that outside a maintenance window ([seller relay setup, "Changing a relay
   later"](seller-frp-setup.md#changing-a-relay-later)).

## 5. Bring it up

`provisioning-values.yaml`, for the chart
[`helm/charts/provisioning`](../helm/charts/provisioning/values.yaml), names the
Secrets, the principals the service trusts, and your definition documents, each
under `definitions` as the sections above write it:

```yaml
global:
  provisioningIdentity: &provisioning
    scheme: ed25519
    identifier: <provisioning principal>
identity:
  principal: *provisioning
  credentialSecret:
    name: provisioning-identity
    key: credential
storefrontIdentity:
  principals:
    - scheme: ed25519
      identifier: <storefront principal>
adminIdentity:
  principals:
    - scheme: ed25519
      identifier: <administrator principal>
sshKey:
  secretName: provisioning-ssh
sshDecryptionKey:
  secretName: provisioning-runtime         # holds config-provisioning-secrets.yml

definitions:
  pools:
    pools:
      - id: vm-default
        label: VM slices
        provider: vm.ansible
        policy_tags:
          deliverable_modes: [vm]
          advertisable_modes: [vm]
          capacity_backing: backed
          region: "California, US"
        provider_config: {}
  hosts:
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
  capacity:
    resources:
      - resource_id: compute-kvm1
        pool_id: vm-default
        resource_type: compute.gpu
        host_id: kvm1
        capacity: {gpu_count: 8, vcpu_count: 192, ram_gb: 2048}
        attributes: {gpu_model: H200, region: "California, US"}

config:
  storefront_site_id: default
  storefront_url: http://vm-storefront-seller:8001
```

Install the two charts from the checkout, with both values files in your directory:

```bash
make seller-install SELLER=vm DIR=~/compute-seller NAMESPACE=compute-seller
kubectl logs deploy/vm-storefront-seller
```

It installs the provisioning chart as the release `vm-provisioning`, waits for it to
start, and then does the same with the storefront chart as `vm-storefront`. The names
matter: the storefront's values name the provisioning release's Service, and
`storefront_url` the storefront's, `<release>-<agent>`.

Each release keeps its database on a volume that outlives `helm uninstall`. After
editing a values file, run the same command again, which upgrades the releases; after
replacing a Secret, restart what reads it with `kubectl rollout restart`. A
service that refuses its configuration does not start and names why in its log; the
operator handbook's
["Storefront configuration under Helm"](operator-handbook.md#storefront-configuration-under-helm)
says how to recover.

Smoke-test that the provisioning pod reaches each host with the mounted key,
naming the host's `ssh_host`, `ssh_user` and pin, one of its `host_keys`, from its
entry:

```bash
make seller-check-host SELLER=vm NAMESPACE=compute-seller \
  HOST=<ssh_host> HOST_USER=<ssh_user> HOST_KEY="<host key>"
```

For an entry that states `ssh_port`, add `HOST_PORT=<ssh_port>`; the check uses port 22
without it. `SUCCESS / ping: pong` means the pod logs in to that host with the mounted
key, under that pin, and can run Ansible there. It does not show that the host's entry
states the same values, or that the host can run a VM.

The storefront's Service, `vm-storefront-seller`, is reachable only inside the
cluster. Route your public endpoint to it — an Ingress, a Gateway, or a
LoadBalancer Service of your own — so that buyers reach it at `base_url`. The
provisioning service needs no public route.

The storefront has no provisioning mode: whether a deal's delivery is mocked or live
is the provisioning service's to decide.

There is no publisher preregistration step. Every publication is signed by the
configured canonical marketplace principal, and the registry creates the
stable publisher subject on its first valid publication.

## 6. Preview and publish

The storefront publishes on its own. It derives listings from every
advertisable pool its trusted sites project, publishes them, refreshes open
listings when their terms change, and closes those whose source no longer
supports them.

You administer it from your own machine, with the administrator key generated
above. Name the storefront and the key in a configuration directory of their own,
`~/compute-seller/operator/arkhai/storefront.toml`, as the handbook's
["Administering a storefront from an operator's machine"](operator-handbook.md#administering-a-storefront-from-an-operators-machine)
describes:

```toml
base_url = "http://<YOUR_PUBLIC_HOST>:8001"

[Identity.principal]
scheme     = "ed25519"
identifier = "<storefront principal>"

[Administrator]
scheme = "ed25519"

[Administrator.credential]
provider = "secret_file.v1"
locator  = "/<absolute path>/compute-seller/keys/administrator.credential"
```

To read the storefront's status, see what its next publication cycle would do, or
run one now rather than wait for the timer:

```bash
export XDG_CONFIG_HOME=~/compute-seller/operator
market-storefront status
market-storefront publish --dry-run
market-storefront publish
```

Before `base_url` is routed, reach the storefront through `kubectl port-forward
svc/vm-storefront-seller 8001` and state `base_url = "http://localhost:8001"` in that
file.

`market-storefront publish --abort-all` closes every open listing. It signs as the
seller, so run it in the pod: `kubectl exec deploy/vm-storefront-seller --
market-storefront publish --abort-all`.
Publication never reopens a listing its seller closed; resume a listing to re-list
it. The storefront's lifecycle pause (`POST /api/v1/admin/lifecycle/pause`) holds
publication with its other loops without affecting trading, and a cycle can still
be run or previewed while held.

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

A buyer can now run
`market buy --resource 'gpu_model=H200' --settlement 'mechanism=alkahest.v1'`
and receive the connection details of a VM created on one of your hosts.

## Offering on-demand and spot

A storefront settling in Arkhai payments can also sell VMs by the period: an
on-demand option, which runs until the buyer stops it or its balance runs out, and
a spot option, which the seller may also stop after a notice. Both are paid period
by period from the buyer's prepaid payments balance, up to the agreed term. The VM
storefront chart's production example,
[`helm/charts/storefront/examples/production-values.yaml`](../helm/charts/storefront/examples/production-values.yaml),
offers both. To offer them from the payments-only values above, layer this file over
them with a second `-f`, in place of their `pricing`:

```yaml
agents:
  seller:
    config:
      Settlement:
        rate_servicing:
          arkhai_payments:
            treatments: [charged, returned]
            setup: false
      pricing:
        default_max_duration_seconds: 86400     # the longest deal: a day
        settlements:
          # On-demand: USD 1.00 an hour, paid by the hour.
          - mechanism: arkhai.payments.v1
            asset: USD/6
            rate: "1.00"
            per: hour
            recurring:
              period: PT1H
              reserve_ahead_seconds: 3600
            mechanism_input:
              payee_account: "<YOUR_PAYEE_ACCOUNT>"
              asset: USD/6
              approval_window: PT10M
              delivery_deadline_seconds: 1800
              dispute_window_seconds: 1296000
          # Spot: the same, and the seller may stop two minutes after its notice.
          - mechanism: arkhai.payments.v1
            asset: USD/6
            rate: "1.00"
            per: hour
            recurring:
              period: PT1H
              reserve_ahead_seconds: 3600
              payee_notice_seconds: 120
            mechanism_input:
              payee_account: "<YOUR_PAYEE_ACCOUNT>"
              asset: USD/6
              approval_window: PT10M
              delivery_deadline_seconds: 1800
              dispute_window_seconds: 1296000
```

- **The declaration.** `Settlement.rate_servicing.arkhai_payments` names the
  partial-period treatments the storefront services: `charged`, the buyer's stop
  paying for the period it started, and `returned`, a seller's stop and the term end
  returning the period in progress, which are the treatments the shipped presets
  price. `setup: false` offers no setup charge beside the rate. Without the table no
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
- **A spot seller's stop.** `market-storefront deals preempt <negotiation-id>
  --operation-key <key>` submits the seller's notice at the payment authority, which
  stops the deal once the notice has run.
- **Withdrawal.** Remove the `Settlement.rate_servicing.arkhai_payments` table, or
  empty its `treatments`, and upgrade the release, which restarts the storefront to
  read the declaration. It then publishes no recurring option, refusing each recurring
  clause `rate_servicing_undeclared`, and a buyer's earlier selection of one is
  refused before acceptance; a deal already under way keeps being serviced to its
  end. `market-storefront publish --dry-run` shows what the next cycle would do to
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
3. **Storefront terms.** State, with `market-storefront pool-override set`, any
   pool term the storefront itself supplies. A per-row `accepted_escrows` value
   has no equivalent; state the clauses it priced as a `settlements` clause list
   in the override or in `[pricing].settlements`.

The storefront's database keeps none of the tables a storefront-held inventory
lived in: the migration after its v0.3.0 baseline drops them
([operator handbook, "Upgrading a deployment"](operator-handbook.md#upgrading-a-deployment)).

## Common pitfalls

- **`registry.auth` keys must match `registry.urls` exactly** —
  scheme, host, port, no trailing slash.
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
