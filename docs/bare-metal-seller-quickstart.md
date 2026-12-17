# Bare-metal seller quickstart

This stack composes the services required to publish exclusive whole-host
capacity, schedule fulfillment through one explicitly trusted site authority,
grant SSH access after settlement, and revoke that access at teardown. It uses
the dedicated wheel-only `arkhai:bare-metal-storefront` image and the ordinary
compute provisioning service; it does not use a direct executor or mock
provisioning.

For VM slices, see [`seller-quickstart.md`](./seller-quickstart.md). A single
Physical Resource may back VM and bare-metal offers only when both listings
use the same stable physical-host identity and their Resource Pools explicitly
declare the relevant `deliverable_modes`.

Whole-host listings can publish Arkhai Payments, Alkahest, and contact exchange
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

- Docker/Podman with Compose v2.24 or later on a Linux host.
- The staged internal wheels and the images built from this checkout.
- A marketplace seller approved by the chosen registry operator, with
  canonical principals and separate service-scoped credentials for the
  storefront and selected-site provisioning authority. The registry operator
  owns its registry signing credential. Agree on the registry's exact public
  origin, response-signing authority and principal, and settlement authority
  with the buyer before publishing.
- A host definitions document declaring a real whole-host SSH target, and a
  dedicated provisioning SSH private-key file.
- A Resource Pool document that explicitly declares `bare_metal`; absence is
  not a permissive default.
- One strict shared settlement configuration, the `[Settlement]` section of the storefront's configuration. A storefront settling through Alkahest requires chain configuration and the wallet key in its Secret overlay, whose account, funded, is the public seller address. A payments-only storefront uses public service, account, and receipt-trust settings without wallet or RPC inputs. Never put a wallet private key, payment credential, or provider object in Compose, the public configuration file, or this document.
- For a paid rehearsal, a separate buyer identity and tenant SSH key, and a TEST payer with funding confirmed by the selected payments authority. Keep the buyer key separate from the seller's Ansible key. Agree a bounded disposable host, price, maximum duration, and cleanup window with the host owner before inviting a buyer.

Use the [marketplace release's bundled buyer CLI](buyer-quickstart.md#1-install)
for this walkthrough. It includes the `bare-metal` commands and the root
`market logs` commands used to recover the buyer's original run. If you install
from wheels, install `arkhai-core-buyer` with both `arkhai-bare-metal-buyer`
and `arkhai-vms-buyer` from the same release. The VM contribution supplies
`market logs`, which reads the run log shared by both domains. To complete the
paid rehearsal, observe authenticated access, teardown, and access revocation
against the disposable host.

## Build the images

```bash
make dist build-provisioning build-bare-metal-storefront
```

The provisioning image defaults to UID and GID 1000. If the owner of the
Ansible key has a different UID, rebuild the provisioning image after placing
the key. Use the same host path as the SSH key mount in your Compose overlay.

```bash
key=/run/operator/site-ssh-key
make build-provisioning APPUSER_UID="$(stat -c %u "$key")" APPUSER_GID="$(stat -c %g "$key")"
```

For the local-registry recipe below, also run `make build-registry`. An
external-registry deployment does not build or start the local registry.

`domains/bare_metal/storefront/Dockerfile` installs the
`arkhai-bare-metal-storefront` wheel from `.dist`. The runtime image does not
copy repository source or resolve an editable sibling package, and it sets no
application setting: the storefront reads every setting from its mounted
configuration files.

## Define the selected site

Create an operator-owned host definitions document outside the repository:

```yaml
hosts:
  - host_id: host-ca-h200-01
    pool_id: whole-host-california
    connection:
      kind: ssh
      version: 3
      public:
        ssh_host: 10.0.0.25
        ssh_user: ubuntu
        public_host: 203.0.113.25
        public_port: 22
        key_path: /home/appuser/.ssh/id_ed25519
        host_keys:
          - ssh-ed25519 <base64 of the machine's public host key>
```

The addresses are documentation values; use your own. `key_path` is the
provisioning SSH key's path inside the container, where your overlay mounts the
site's key (below); the document never carries a key. `host_keys` is the
machine's pin: its OpenSSH public keys, each its type and base64 without a
comment, read from the machine's console or your provider rather than over the
network. The provisioning service checks the machine against it before every
job and refuses one presenting another key, or with no pin, before the job
starts. You may leave `host_keys` out and capture the key once the service
runs, after comparing the fingerprint the machine presents with the one it
shows you (the operator handbook's
["Capturing and rotating a host key"](operator-handbook.md#capturing-and-rotating-a-host-key));
no job runs against it until it is pinned.

The provisioning service reconciles the document at startup whenever it
changes, after the pool document. List only execution hosts. Each entry declares
its whole host: its `pool_id` places it in that pool, which must exist, and an
entry with none unplaces it; an omitted `enabled` enables it. A host the
document does not name is left as it is and logged as not named. A document the
service cannot apply — one naming a pool that does not exist, say — stops it
from starting, naming the problem. Registering a host declares none of its
capacity: a machine is sold only once you register it as a Physical Resource,
as "Start and inspect" below describes. The operator handbook's
["Host definitions"](operator-handbook.md#host-definitions) describes the
document's rules in full.

Create a Resource Pool document outside the repository. The pool id must match
the host entry's `pool_id`; executor connectivity remains service-owned:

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

The document is authoritative: pools it stops naming are disabled. It need not
name any particular pool, `default` included. A mounted pool document also
replaces the provisioning service's seed. Without one, a fresh site storing no
pool is seeded at startup with `vm-default` and `bare-metal-default`, which sell
nothing until capacity is declared into them; set `pool_seed_path` to another
pool document to seed different pools while administering them through the API,
or to an empty value to start with none. The operator handbook's
["Pool definitions"](operator-handbook.md#pool-definitions) covers the pool
document and the seed, under Helm too.

Every pool must declare `advertisable_modes` — the offering modes its listings
may name — and `capacity_backing`. A `backed` pool may advertise only modes it
also delivers. The service refuses a pool document, and refuses to start, when
an entry omits either declaration; nothing is defaulted.

The bare-metal provider rejects pool-local playbook paths, inventory groups,
credentials, and executor targets. The service-owned
`bare_metal_playbook_path`, the selected Physical Resource, and the registered
host record it names determine execution. The playbook is fixed into each grant
and reclaim when it is prepared, so changing the setting affects only jobs
prepared afterwards.

Edit the document and restart the provisioning service to add or change a host;
a restart with the document unchanged applies nothing, so changes made through
the API survive it. Check a changed document first with `POST
/api/v1/hosts/definitions/import` and `"validate_only": true`. Work runs only
against registered hosts, never against the file. A host's `public_host` and
`public_port` are the endpoint a buyer is given: the route a tenant takes to the
machine, each falling back to the connection's own address and port when the
entry states none. For a relay-backed pool, the buyer receives the leased relay
endpoint instead. The provisioning service's own route stays `ssh_host` and
`ssh_port`. Every host is stored as an `ssh` connection at version 3; a host
stored at an earlier version runs nothing until it is submitted again at
version 3, or the upgrade's migration rewrites it.

The Ansible INI inventory remains Ansible's own host list for preparing hosts,
and the input of `POST /api/v1/hosts/import`, which registers hosts from it on a
running service; the service does not read it at startup. A site that stated
`inventory_path` or `inventory_ini` must remove it before upgrading, since the
service refuses to start while either is stated; the upgraded service keeps
every registered host. The operator handbook's
["Upgrading from an INI inventory"](operator-handbook.md#upgrading-from-an-ini-inventory)
gives the steps, from a first start with `hosts: []` to a document made from
the registry's export.

For a relay-backed pool, set `provider_config.relay_id` to the registered
buyer relay id. Keep the host's management connection independent of its
buyer route. The relay must already have its token, active grant key and checked
admission plugin; follow [seller relay setup](seller-frp-setup.md). Grant creates
a per-lease proxy through `frpc-buyers`, carrying the signed port grant; the
result names the relay endpoint rather than the management SSH address.

Prepare a relay-backed host with
`domains/bare_metal/provisioning/iac/ansible/playbooks/host-kit/host-setup.yaml`
from `domains/bare_metal/provisioning/iac` with
`ANSIBLE_CONFIG=ansible/ansible.cfg`, the operator-owned inventory and relay
connection variables `frp_server_addr`, `frp_server_port` and `frp_auth_token`.
This prepares `frpc-buyers`; granting a relayed lease also ensures that client
is prepared. If a bounded working-data policy is selected, supply its separate
`bare_metal_working_data_policy` during host preparation. Do not put relay
tokens or grant keys in pool provider extras. A host reached through a management tunnel in a pool without a
buyer relay must explicitly set a tenant-reachable `public_host` and `public_port`;
the management tunnel's endpoint is not an implicit buyer route.

Reclaim removes the lease's proxy, terminates tenant processes and sessions,
checks activity has ended, and applies the configured key/account policy. It does
not merely remove an SSH key while leaving an established tenant session alive.
A relay port remains quarantined until its grant expiry plus the reuse margin;
released capacity does not imply immediate port reuse. Working-data deletion is
an additional configured policy, not a promise implied by key revocation.

### Bounded working-data policy

Use the operator-only `bare-metal-working-data` host-preparation role to
install the protected helper and policy. Create the required protected state
and cleanup roots in the host's actual mount namespace before initialization.
Initialize only through the explicit host-preparation option; normal grant and
reclaim never initialize, reset, adopt or rebuild the UID/GID ledger. Select the
bounded policy and its policy ID in provisioning configuration before new
grants. Existing grants retain their selected policy through reclaim, and
existing grants cannot be adopted into bounded cleanup.

The helper removes only attributable data under its configured roots and
refuses unknown activity or ownership rather than widening its scope. A refusal
keeps the teardown failed and capacity held for recovery. On rollback, disable
new bounded grants and preserve the host ledger; a structurally valid older
ledger cannot identify itself as rolled back. Quarantine a host after known or
suspected ledger rollback until its history is verified or the host is
decommissioned. Do not restore the host ledger from a service database backup.

The pool declaration is authoritative. Do not add `vm` merely to make a
request pass; add it only if the same pool and executor can actually deliver
that mode.

## Prepare service credentials

Use separate owner-readable files:

- For a locally operated registry, the registry operator's signing credential.
  An external registry needs no registry signing credential in the seller’s stack.
  Keep its write bearer in the Secret overlay for the exact registry origin.
- the storefront's signing credential file, holding only the credential its
  `[Identity.principal]` expects, which the overlay mounts read-only where its
  `[Identity] credential_file` names it;
- the storefront's Secret overlay, `storefront.secrets.toml`: for Alkahest, the
  seller wallet's `[Wallet] private_key`, and any other secret setting, such as a
  delivery sink's credentials;
- the provisioning authority's signing credential file, holding only the
  credential its site profile's `identity` expects, mounted where its
  `identity.credential_file` names it;
- the Ansible key for the selected host. The example mounts
  `/run/operator/site-ssh-key`. Keep the source key outside the checkout,
  in an owner-only directory with mode 0600 on the file.

The files must be regular owner-readable files. A credential file holds the
credential as its scheme encodes it — unpadded base64url for `ed25519`,
hexadecimal for `eip191` — and nothing else, a trailing newline aside. Each
service reads its file once at startup and refuses to start when it is missing or
signs as another principal; the storefront and the provisioning service also refuse
to start while `ARKHAI_IDENTITY_CREDENTIAL` is set in their environment. Do not
reuse one principal or credential across services, and do not commit credential
values.

## Configure public bindings

`compose.bare-metal.yml` holds topology only, and services refuse to start
without deployment bindings. The local recipe uses your site overlay and its
local registry. To use an operator-supplied signed registry instead, add the
optional external-registry overlay below after the site overlay. The site
overlay still supplies the storefront and provisioning bindings; the added
overlay leaves the local registry inactive and removes only its two dependency
edges. Keep `local-registry` absent from `COMPOSE_PROFILES`. Use a new
seller-owned Compose project for this variant. Values in angle brackets are
deployment inputs, not defaults; overlay paths resolve against the repository
root, the directory of the first `-f` file.

Create `compose.bare-metal-external-registry.yml`:

```yaml
services:
  bare-metal-registry:
    profiles: [local-registry]
  bare-metal-provisioning:
    depends_on:
      bare-metal-registry: !reset null
  bare-metal-storefront:
    depends_on:
      bare-metal-registry: !reset null
```

The reset syntax removes only each service's dependency on the local registry.
It leaves the inherited Redis-to-provisioning and provisioning-to-storefront
healthy dependencies required. Compose v2.24 or later is required for this
overlay syntax. The local recipe remains the original required healthy
dependency graph.

For local-registry deployments only, `/run/operator/registry/config-registry.env`
supplies the registry's profile:

```bash
REGISTRY_AUTHORITY_ID=bare-metal-registry
REGISTRY_AUTHORITY_SCHEME=<scheme>
REGISTRY_AUTHORITY_IDENTIFIER=<canonical-identifier>
REGISTRY_AUTHORITY_CREDENTIAL_FILE=/run/secrets/arkhai/registry-identity/credential
REGISTRY_DESCRIPTOR_BASE_URL=<externally reachable registry URL>
REGISTRY_DESCRIPTOR_DISPLAY_NAME="<display name>"
REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY="<public operator identity>"
```

Do not create or mount this local-registry profile for the external-registry
recipe; its operator owns the signing credential and descriptor.

`/run/operator/config-site.yml`, the site's profile. The provisioning service
trusts the storefront's principal and binds it to the site:

```yaml
identity:
  scheme: "<scheme>"
  identifier: "<canonical-site-authority-identifier>"
  credential_file: "/var/run/secrets/arkhai/provisioning-identity/credential"
storefront_identity:
  scheme: "<scheme>"
  identifier: "<canonical-identifier>"
storefront_site_id: "california-1"
admin_identity:
  scheme: "<scheme>"
  identifier: "<canonical-admin-identifier>"
```

For the local-registry recipe, `compose.bare-metal-site.yml` also binds the
local registry profile and its operator-owned signing credential:

```yaml
services:
  bare-metal-registry:
    environment:
      - CONFIG_DIRECTORY=/etc/arkhai/registry
      - ACTIVE_PROFILES=registry
    volumes:
      - /run/operator/registry:/etc/arkhai/registry:ro
      - /run/operator/registry-credential:/run/secrets/arkhai/registry-identity/credential:ro
  bare-metal-provisioning:
    environment:
      - CONFIG_DIRECTORY=/app/config
      - ACTIVE_PROFILES=docker,site
    volumes:
      - ./provisioning/compute/service/src/compute_provisioning_service/config/config.yml:/app/config/config.yml:ro
      - ./provisioning/compute/service/src/compute_provisioning_service/config/config-docker.yml:/app/config/config-docker.yml:ro
      - /run/operator/config-site.yml:/app/config/config-site.yml:ro
      - /run/operator/host-definitions.yaml:/run/config/host-definitions.yaml:ro
      - /run/operator/resource-pools.yaml:/run/config/resource-pools.yaml:ro
      - /run/operator/site-ssh-key:/home/appuser/.ssh/id_ed25519:ro
      - /run/operator/provisioning-credential:/var/run/secrets/arkhai/provisioning-identity/credential:ro
  bare-metal-storefront:
    volumes:
      - /run/operator/storefront.toml:/etc/arkhai/storefront.toml:ro
      - /run/operator/storefront.secrets.toml:/etc/arkhai/storefront.secrets.toml:ro
      - /run/operator/storefront-credential:/var/run/secrets/arkhai/storefront-identity/credential:ro
```

For the external-registry recipe, create `compose.bare-metal-site.yml` with
only the `bare-metal-provisioning` and `bare-metal-storefront` service entries
from that example. Do not include the `bare-metal-registry` entry or create its
local registry profile and credential files. The same site and storefront
bindings are used; the registry URL and trust pin in `storefront.toml` name the
external authority.

The site starts without its SSH key, which Ansible reads only when a job runs, so
a missing key fails the first delivery rather than startup.

The storefront itself reads its settings only from files under
`$XDG_CONFIG_HOME/arkhai/`: the operator's `storefront.toml`, the Compose stack
mounting it and the Secret overlay at `/etc/arkhai/`. The keys are the VM
storefront's for the same concepts; the packaged `settings.toml` documents every
key and its default. A minimal Alkahest seller's `storefront.toml`:

```toml
base_url = "https://seller.example"

[Identity]
credential_file = "/var/run/secrets/arkhai/storefront-identity/credential"   # where the overlay mounts it

[Identity.principal]
scheme     = "<scheme>"
identifier = "<canonical-identifier>"   # the storefront principal the site profile names

# Pin the operator’s own public principal.
[Identity.administrators.operator]
principals = [{ scheme = "ed25519", identifier = "<operator-public-principal>" }]

# The site's service peer: the provisioning authority's principal.
[Identity.service_peers.california_1_site]
role       = "service"
site_id    = "california-1"
principals = [{ scheme = "<scheme>", identifier = "<canonical-site-authority-identifier>" }]

[capacity]
placement = "fill_first"

[capacity.sites]
california-1 = "http://bare-metal-provisioning:8081"

[registry]
urls = ["<exact public registry origin>"]

[registry.authorities."<exact public registry origin>"]
authority  = "<registry response-signing authority>"
principals = [{ scheme = "<scheme>", identifier = "<canonical-registry-identifier>" }]

[Settlement]
schema_version = 1
priority = ["alkahest.v1"]

[Settlement.alkahest]
enabled = true

[Settlement.alkahest.address_books]
# <chain> = "<address book>", unless the chain's addresses are built in

[Wallet]
# Optional: derived from the key; an address naming another account leaves
# Alkahest unready.
# address = "<public-settlement-address>"

[Chains.<chain>]
rpc_url = "<rpc-url>"

[pricing]
# Each publication clause is complete; a pool's storefront override may replace them.
settlements = [
  { mechanism = "alkahest.v1", asset = "<token-address>", rate = "<rate>", per = "hour", mechanism_input = { chain = "<chain>", escrow_kind = "erc20_escrow_obligation_default" } },
]
default_max_duration_seconds = 7200
```

and its `storefront.secrets.toml`, mounted read-only from the overlay file:

```toml
[Wallet]
private_key = "<seller wallet key>"

# Only when the registry requires authenticated writes:
[registry.auth]
"<exact public registry origin>" = "<registry write bearer>"
```

For a local-registry deployment, use `http://bare-metal-registry:8080` and
its configured authority/principal in both the seller and buyer. For an
external registry, the origin, authority, and principal must match that
registry's signed descriptor and the buyer's registry trust configuration
exactly. Keep the selected site's `storefront_identity` bound to this
storefront's principal; that site identity and the registry response-signing
principal serve distinct trust checks. If writes need a bearer, configure it
only in `storefront.secrets.toml` for the exact origin. The external path does
not use the local registry's signing file or credential mount.

Pin the operator’s own public principal under `[Identity.administrators.operator]`.
Configure `bare-metal-storefront` on the operator’s machine using
[the operator handbook](operator-handbook.md#administering-a-storefront-from-an-operators-machine).
Verify the signed status for that operator before changing publication.
The provisioning site has a separate administrator authority.

Each `[capacity.sites]` entry is an exact trust binding: the site's URL, an
HTTP(S) origin with no path, credentials, query, or fragment, and exactly one
service peer bound to it. The storefront seeds the peer into its durable identity
state when it starts; from then on the site's responses and callbacks are verified
against the peer's active principals, which rotate through the storefront's
identity routes (`admin_initiate_identity_rotation`,
`admin_complete_identity_rotation`, `admin_get_identity_status`). After a rotation,
update the peer's `principals` to name the replacement before the next restart:
startup refuses configuration that no longer covers the peer's durable principals.
The storefront does not infer a site from inventory, payload fields, reachability,
or list order. With `most_available`, it compares authoritative capacity
projections only among the listed trusted sites.

### Configure the first TEST offers

Prepare contact exchange and its custody key before the
storefront's first startup: a configured `[Settlement.contact]` section requires
a usable `[introduction_custody] keyset` in the Secret overlay even when the
contact mechanism is temporarily disabled. Use an operator-generated Tink
AES-256-GCM keyset; the committed development keysets are public and must not
protect real seller or buyer contacts.

For the single configured site, add the following public settings to
the dedicated TEST storefront's `storefront.toml`. Replace the Alkahest example's
`[Settlement]` tables with these tables. Remove the `[Wallet]` table, each
`[Chains.<chain>]` table, and any Alkahest clauses in `[pricing].settlements`.
Remove the Alkahest `[Wallet]` table from `storefront.secrets.toml` as well.
Startup rejects leftover wallet or chain settings when there is no Alkahest
section. Keep other deployments and their accepted deals on their original
settlement configuration. Include every enabled mechanism in the priority list.

```toml
[Settlement]
schema_version = 1
priority = ["contact-exchange.v1", "arkhai.payments.v1"]

[Settlement.arkhai_payments]
enabled = true
service_url = "https://<APPROVED_TEST_PAYMENTS_SERVICE>"
service_identity = { scheme = "ed25519", identifier = "<TEST_RECEIPT_SIGNER>" }
fee_bps = 250 # example policy; use the seller-approved fee
livemode = false
# api_key belongs only in storefront.secrets.toml.

[Settlement.contact]
enabled = true
contact_payload = { email = "<SELLER_CONTACT>" }

[Settlement.contact.profiles.default]
channel = "email"
terms = "<PUBLIC_RESPONSE_TERMS>"
```

For one site, `contact_payload` is the seller's contact. With multiple sites,
use `[Settlement.contact.origins.<site_id>] contact_payload` for each site
instead. `terms` and `channel` are public; the contact is not published. Put the
TEST API key and valid keyset in `storefront.secrets.toml`.

```toml
# storefront.secrets.toml
[Settlement.arkhai_payments]
api_key = "<TEST_PAYMENTS_API_KEY>"

[introduction_custody]
keyset = '''<operator-generated valid Tink AES-256-GCM JSON keyset>'''
```

Replace the placeholders from your credential store before startup. Use the
payment service's TEST receipt identity and set `livemode = false` for both
buyer and seller. For the buyer, configure `[bare_metal]` with the registry
URL, registry authority and signing principal, and TEST payer account; configure
its nested `[bare_metal.arkhai_payments]` with the same TEST service URL and
receipt identity, `enabled = true`, `livemode = false`, and an `api_key_env`
whose environment variable contains the buyer's TEST API key. Never put that
key in the buyer TOML. See
[`contact-exchange configuration`](../openspec/specs/contact-exchange-settlement/configuration.md#contact-exchange-contacts),
[`introduction custody configuration`](../openspec/specs/introduction-custody/configuration.md#the-keyset),
and the operator handbook's
[storefront custody procedure](operator-handbook.md#introduction-custody-on-a-storefront).

## Start and inspect

From the directory containing the Compose files, define `bare_metal_compose`
for your registry choice. For a local registry, use this definition.

```bash
bare_metal_compose() {
  docker compose -p bare-metal-local \
    -f compose.bare-metal.yml -f compose.bare-metal-site.yml "$@"
}
```

For an external registry, use this definition.

```bash
bare_metal_compose() {
  docker compose -p bare-metal-external \
    -f compose.bare-metal.yml -f compose.bare-metal-site.yml \
    -f compose.bare-metal-external-registry.yml "$@"
}
```

Install the storefront CLI on the operator's machine, verify it against the
deployed release, and configure the separate key and trusted storefront using
[the operator handbook](operator-handbook.md#administering-a-storefront-from-an-operators-machine).
Set `SELLER_OPERATOR_CONFIG_HOME` to the operator profile's configuration root
and confirm the operator can read signed status before sending any change.
The operator shell passes an override file to the CLI on standard input.

```bash
bare_metal_storefront() {
  XDG_CONFIG_HOME="${SELLER_OPERATOR_CONFIG_HOME:?set the operator config root}" \
    bare-metal-storefront "$@"
}
```

Render the Compose configuration and check the actual SSH key mount with a
one-off provisioning container. The check prints only numeric UIDs and
requires `appuser` to own and be able to read the mode-0600 file.

```bash
bare_metal_compose config --quiet
bare_metal_compose run --rm --no-deps -T --entrypoint sh bare-metal-provisioning -ec '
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
UID with the key owner. Use the matching-UID build when needed and rerun
the check before starting. Keep the key mode at 0600.

#### Configure the optional unbacked pool

For machines you deliver directly, add this entry to the existing
authoritative `pools` list. Keep the backed pool and other entries and apply
the complete document before starting provisioning.

```yaml
pools:
  - id: whole-host-direct
    label: Whole Host, arranged directly
    provider: bare_metal.ansible
    enabled: true
    policy_tags:
      deliverable_modes: []
      advertisable_modes: [bare_metal]
      capacity_backing: unbacked
      region: California, US
    provider_config: {}
```

#### Start the services

If provisioning is already running and you amended the mounted pool document,
recreate the provisioning container so startup reconciles the new pool list:

```bash
bare_metal_compose up -d --no-deps --force-recreate bare-metal-provisioning
```

Start any remaining services and check their health. After the health checks,
continue to [Register an unbacked resource](#register-an-unbacked-resource)
for the optional pool.

```bash
bare_metal_compose up -d
bare_metal_compose ps
curl -fsS http://localhost:8000/health
curl -fsS http://localhost:8081/health
```

For a local registry, also check `http://localhost:8080/health`. The external
variant starts the storefront, provisioning service, and Redis. Verify signed
registry reads through the configured external origin and buyer client.
Use the same Compose helper on restart, then repeat the lifecycle staging
steps below.

Register the same host as one exclusive Physical Resource through
`SiteCapacityAdminClient.register_resource` using the configured provisioning
administrator signer and exact provisioning-authority trust. Begin with its
publication disabled so startup cannot expose a candidate. The authenticated
`PUT /api/v1/capacity/resources/<physical-resource-id>` body is:

```json
{
  "resource_type": "compute.bare-metal",
  "pool_id": "whole-host-california",
  "host_id": "host-ca-h200-01",
  "capacity": {"units": 1, "gpu_count": 8, "vcpu_count": 192, "ram_gb": 2048, "disk_gb": 7680},
  "attributes": {
    "gpu_model": "H200",
    "physical_host_id": "<provider-stable-host-id>",
    "allocation_mode": "exclusive",
    "bare_metal_publication": {
      "enabled": false,
      "access_methods": ["ssh"]
    }
  },
  "enabled": false
}
```

The declaration is where the listing's hardware comes from. `capacity` holds
exactly one `units`, which is the machine a buyer reserves, and the hardware that
machine contains, under the compute family's names: `gpu_count`, `vcpu_count`,
`ram_gb`, and `disk_gb`. `attributes.gpu_model` names its GPU. The listing
publishes those values where the compute registry's filters read them, so a
buyer asking for `gpu_model=H200 gpu_count>=8` finds it. `gpu_count` and
`gpu_model` are stated together or not at all: a machine without GPUs omits
both, publishes no GPU key, and is found by a buyer bounding `vcpu_count` or
`ram_gb` but by no query bounding a GPU field. Every quantity is optional, but a
declaration must state at least one besides `units`. A capacity key outside
those names, a `units` other than one, a quantity that is not a positive integer
(`gpu_count: 0` included), a GPU count without a model or a model without a
count, or a declaration stating nothing besides `units` holds the machine's
listing and is reported by name.

The URL path's Physical Resource id, the `host_id`, and `physical_host_id` are
separate fields with the exact values shown by their roles. `host_id` is the
host's registered id, its entry's `host_id` in the host definitions document;
`physical_host_id` identifies the physical machine for cross-mode accounting.
Do not substitute the provider id or public IP for the host id.
`physical_host_id` and `allocation_mode` belong at the top level of
`attributes`, where the site authority's exclusive/shareable accounting reads
them; `bare_metal_publication` carries only whether the machine is offered and
how it is reached. Hardware stated anywhere else, such as a `capabilities` map
inside `bare_metal_publication`, is not published, and the round reports it as
ignored.
Everything in `attributes` is published to storefronts. Registration is
independently idempotent and must complete before publication.

A declaration the site cannot build a bare-metal view from — a backed one with no
`host_id`, no `access_methods`, or no `physical_host_id`, a missing or invalid
`allocation_mode`, or a private-looking capacity or capability key — is still
projected, without the view and with the reason, and the storefront reports it as
`publication_view_unbuildable`. Its open listing is held until you correct the
declaration; disabling the declaration still closes it.

#### Register an unbacked resource

Register each machine in the pool as a disabled Physical Resource without a
host. Keep both publication switches off until the storefront is paused and
the intended contact offer is configured.

```json
{
  "resource_type": "compute.bare-metal",
  "pool_id": "whole-host-direct",
  "capacity": {"units": 1, "gpu_count": 8, "vcpu_count": 192, "ram_gb": 2048, "disk_gb": 7680},
  "attributes": {
    "gpu_model": "H200",
    "allocation_mode": "exclusive",
    "bare_metal_publication": {"enabled": false}
  },
  "enabled": false
}
```

After registering the disabled resource, use the configured signed site
client to read the resource-pool projection:

```text
GET /api/v1/capacity/site-resource-pools
```

Verify the selected site's response contains `whole-host-direct` and the
disabled resource before writing its override. The site groups registered
resources into pool rows, so an empty pool has no row. Repeat the signed
read after a restart.

The shape, region, and asking-rate rules are a backed machine's. Its listing
publishes `capacity_backing: unbacked` and carries no `host_id`,
`physical_host_id`, or `access_methods`, even where the declaration names a host,
since nothing the marketplace delivers stands behind them; a buyer finds it with
`capacity_backing=unbacked`. It is never judged against availability, so it never
closes as leased, and it is never reserved, scheduled, or fulfilled. It publishes
only settlement options bare metal does not fulfil through capacity, which today
means contact exchange: enable `[Settlement.contact]` with a contact for the site
and a profile, here `[Settlement.contact.profiles.default]` (see
[Contact-exchange contacts](../openspec/specs/contact-exchange-settlement/configuration.md#contact-exchange-contacts)), and offer it to
the pool through a `contact-exchange.v1` clause, in `[pricing].settlements` or, to
keep it to this pool, save this pool override to `override.json`:

```json
{
  "site_id": "california-1",
  "pool_id": "whole-host-direct",
  "offering_mode": "bare_metal",
  "settlements": [
    {"mechanism": "contact-exchange.v1", "asset": "introduction", "mechanism_input": {"profile": "default"}}
  ]
}
```

For either unbacked settlement path, follow [Pause publication](#pause-publication)
and confirm the loops are held before reading or applying an override.
For the optional override below, verify that the site's
live resource-pool projection already contains `whole-host-direct` with
resource publication disabled. Read back the override for
`california-1/whole-host-direct` in mode `bare_metal` before enabling the
resource.

```bash
bare_metal_storefront pool-override set --file /dev/stdin < override.json
bare_metal_storefront pool-override get --site california-1 \
  --pool whole-host-direct --mode bare_metal
```

If you are using configured terms for the unbacked offer, skip the override
write and run this read-back for the same scope.

```bash
bare_metal_storefront pool-override get --site california-1 \
  --pool whole-host-direct --mode bare_metal
```

Follow [Verify the selected pool's settlement terms](#verify-the-selected-pools-settlement-terms)
to identify the winning input. Use the verified
`california-1/whole-host-direct` scope in the refresh and preview steps below.

While still paused, [enable the resource and refresh the projection](#enable-the-physical-resource-and-refresh)
for this unbacked pool, then [preview and publish the offer](#preview-and-publish-the-offer).
Verify the signed listing is unbacked and offers only the intended contact
option before inviting a buyer.

A deal on it settles by introduction: once the buyer reveals it, each party
receives the other's contact through its `[Delivery]` sinks, and the deal has no
settlement or fulfillment, so a settle request is answered 409 and its fulfillment
routes 404. A pool whose clauses leave such a listing no option refuses it, as the
[publication preview](#preview-and-publish-the-offer) below describes.

### First offers and buyer discovery

The unbacked example above is an introduction-only advertisement arranged
outside marketplace fulfillment. It is not a route to a reserved rental. For a
real buyer journey, use the backed whole-host pool and the enabled pinned SSH
host described above.

With the [first TEST offer settings](#configure-the-first-test-offers) in place,
use a pool override to select only the introduction for the first offer. Write
this JSON to an owner-only `override.json` with the actual site and backed pool
IDs.

```json
{
  "site_id": "california-1",
  "pool_id": "whole-host-california",
  "offering_mode": "bare_metal",
  "settlements": [
    {"mechanism": "contact-exchange.v1", "asset": "introduction", "mechanism_input": {"profile": "default"}}
  ]
}
```

#### Pause publication

For the first offer, start with the backed Physical Resource's publication
disabled. Before changing the offer, record the current signed listings and
accepted deal IDs for comparison.

##### Pause and check the lifecycle loops

With the storefront running, use the
authenticated storefront administrator client to call
`POST /api/v1/admin/lifecycle/pause`. Read `GET /api/v1/system/status` through the
same client and confirm every lifecycle loop is paused. This is process-local;
a restart clears it. It pauses lifecycle loops, not buyer negotiations, and a
dry run alone does not stop publication.

#### Verify the selected pool's settlement terms

Keep the lifecycle loops paused and resource publication disabled. Verify the
intended site and pool from the site declaration before staging the resource.
For an override write, the pool must already appear in the site's live
resource-pool projection. An unprojected pool returns 404. The override
write attempts its own storefront projection refresh. After enabling the
resource, run and verify the explicit refresh in the next step.

For the unbacked pool, retain the exact scoped read-back above.
For a backed introduction-only override, apply the file with this command.
For inherited terms, skip this write.

```bash
bare_metal_storefront pool-override set --file /dev/stdin < override.json
```

For either backed path, read back the stored terms for the exact scope:

```bash
bare_metal_storefront pool-override get --site california-1 \
  --pool whole-host-california --mode bare_metal
```

##### Resolve settlement terms

The read-back shows the stored override for that scope. An HTTP 404 with
the specific `no override` error means the scope has no override. Continue
through the lower tiers for that result or for a stored override whose
read-back omits `settlements` or shows `"settlements": null`. Resolve other
read errors before proceeding. Inspect the selected
pool's pricing hints in the intended site declaration and check the
storefront's configuration. The resolver takes the settlement list from the
first tier that defines one, in this order:

1. The storefront override for the exact site, pool, and mode.
2. The pool's GPU-model hint, `policy_tags.pricing.gpu.<model>.settlements`, when the listing has a GPU model.
3. The pool-wide `policy_tags.pricing.settlements` hint.
4. The storefront's GPU-model default, `[pricing.defaults.gpu.<model>].settlements`, when present.
5. The storefront's flat `[pricing].settlements` fallback.

A missing, null, or non-list pool hint falls through. An empty pool hint
or configured settlement list supplies zero clauses and leaves no publishable
settlement option. The override write rejects an empty settlement list with
HTTP 422. An override that specifies only other terms can omit `settlements`
or set it to `null` to inherit the settlement list. Check
the intended winning input before staging, then verify it again using the
refreshed projection before allowing publication.

#### Enable the Physical Resource and refresh

After verifying the terms for the selected pool, stage the intended
`bare_metal` pool and resource declaration with the loops still paused.
For a backed offer, confirm it names the intended registered host. In the
Physical Resource declaration, set both the resource's `enabled` and
`attributes.bare_metal_publication.enabled` to `true` if they are still
disabled. Preserve the rest of the declaration.

##### Read and refresh the projection

Read the configured site's current projection identity through its signed site
client.

```text
GET /api/v1/capacity/site-resource-pools/version
GET /api/v1/capacity/site-capacity-buckets/version
```

Bare-metal publication reads the resource-pool projection; record any relevant
capacity-bucket version only when the site configuration uses it. Still while
held, explicitly load the site's updated projections:

```text
POST /api/v1/admin/lifecycle/site-projections/run-cycle
```

Require the response and authenticated system-status view to identify the
configured site, show the resource-pool family as `loaded`, and report a
revision and digest matching the site's post-change version plus a
`fetched_at` later than the staged change. The bare-metal storefront reads the
resource-pool projection for its publication source; capacity buckets are not a
required family for this bare-metal path. If a relevant family is absent,
`stale`, invalid, unavailable, or has a mismatched identity, keep the loops
paused and resolve the source problem. Do not interpret an unloaded projection
as an empty pool.

#### Preview and publish the offer

With the matching post-refresh projection loaded, verify the effective
settlement terms again using its selected pool, the storefront configuration,
and the exact scoped override read-back. Read the list from the winning
input in the order above. The dry run checks the planned publication action
and its source. Run it while the loops remain paused.

```bash
bare_metal_storefront publish --dry-run
```

Require the report to identify the intended candidate and source. Check the
configured registry with the buyer's authenticated client: a newly eligible
candidate must not yet be published while loops are held, while previously
signed records are compared by captured ID and are not expected to disappear.
If the candidate or source is omitted, or any required input is incomplete,
stale, invalid, or unavailable, remain paused. Only after these checks pass,
call `POST /api/v1/admin/lifecycle/resume` with the authenticated administrator
client, then use `market --config <buyer.toml> bare-metal list --config <buyer.toml>` and
`market --config <buyer.toml> bare-metal show <listing-id> --config
<buyer.toml>` to verify the signed listing, publisher, backing and selected settlement
option in the intended registry. For a backed offer, also verify the host
access method. For the
first offer, require that the listing advertises only the rateless introduction
option before inviting the buyer.

#### Complete the introduction

Use the signed introduction listing verified above. Use the buyer's
configured registry profile for both command scopes.

```bash
market --config <buyer.toml> bare-metal list --config <buyer.toml>
market --config <buyer.toml> bare-metal show <listing-id> --config <buyer.toml>
market --config <buyer.toml> bare-metal request-introduction <listing-id> \
  --option-id <introduction-option-id> --config <buyer.toml>
```

The buyer command verifies the advertised rateless option and negotiates the
introduction. Confirm the result is `agreed` and retain the returned `run_id`
and listing ID. Use the same buyer profile and an approved TEST contact to
complete the exchange.

```bash
market --config '<buyer.toml>' bare-metal settlement contact introduce \
  --run-id '<INTRODUCTION_RUN_ID>' --contact 'email=<APPROVED_TEST_BUYER_EMAIL>' \
  --config '<buyer.toml>'
```

Verify that `counterparty_contact` matches the seller's configured contact.
Keep contact values in the restricted rehearsal record. Both steps complete
without payment, reservation, or host provisioning.

#### Prepare a paid Arkhai production offer

Use the payee account, Payments origin and receipt-signing identity supplied
through Sell. Put the Payments key in `[Settlement.arkhai_payments].api_key`
in the private overlay. Use `livemode = true` only for the approved production
configuration. Run the balance check from the configured storefront with
`bare-metal-storefront check-payments --account SELLER_ACCOUNT`. This proves
that the credential can read the named seller balance.

Read the trusted registry's signed descriptor for any dispute recommendations.
If the descriptor has no appropriate authority, ask Arkhai for its public
`[[Dispute]]` configuration. It names the interface, origin, authority account,
public record key, supported mechanisms and minimum dispute and case-hold
windows. Match the full authority identity in a private
`[[DisputeCredential]]` entry. See
[Dispute authority preferences](../openspec/specs/settlement-configuration/configuration.md#dispute-authority-preferences).
Use the running storefront container and its existing overlay and TLS mounts
for the read-only Mediation check. Set `DISPUTE_ORIGIN` to the selected
authority's exact origin from the signed registry recommendation or local
`[[Dispute]]` entry. Verify that the origin and authority identity match the
scoped `[[DisputeCredential]]` before running the check.

```bash
bare_metal_compose exec -T bare-metal-storefront python - "$DISPUTE_ORIGIN" <<'PYTHON'
import sys

from arkhai_bare_metal_storefront.config import load_storefront_settings
from market_arkhai_mediation.access_check import check_configured_mediation_access
from market_deal_lifecycle.configuration import dispute_config


def credentials():
    settings = load_storefront_settings()
    return dispute_config(settings.model_dump(), role="seller").credentials


try:
    result = check_configured_mediation_access(credentials, sys.argv[1])
except ValueError:
    raise SystemExit("Use the exact configured dispute authority origin.") from None
print(result.json_line())
raise SystemExit(0 if result.ok else 1)
PYTHON
```

An `ok` outcome confirms respondent access, including when the listing is
empty. For `failed`, fix the reported configuration, credential, transport or
refusal step before proceeding. The check prints neither the credential nor
the case contents. The [operator handbook](operator-handbook.md#payments-access)
describes how the two service checks differ.

For the pool override, use the shape in the [reserved TEST example](#reserved-test-rental)
with the approved live account and terms. Use `USD/6` in both fields of the
paid clause. For example, these fields yield 500,000 units per hour in the
signed offer:

```json
{
  "mechanism": "arkhai.payments.v1",
  "asset": "USD/6",
  "rate": "0.50",
  "per": "hour",
  "mechanism_input": {
    "asset": "USD/6",
    "payee_account": "<SELLER_ACCOUNT>"
  }
}
```

Merge these fields into the complete pool override, keeping the other options.
Use the approved approval window, delivery deadline and dispute window from
the complete clause. A scheduled start promises usable access at that time.
Qualify cancellation and full refund for missed delivery in TEST before
offering a scheduled live rental.

While publication is paused, verify the complete effective clause from the
[settlement read-back](#resolve-settlement-terms) and confirm the selected
authority. [Run the publication preview](#preview-and-publish-the-offer) to
check the intended candidate and its source. After the seller approves those
checks and resumes publication, verify the signed registry option, both asset
fields, rate, payee and authority before inviting a buyer.

#### Reserved TEST rental

Before changing the offer, confirm that the paid path uses an authorized TEST
payments service, that `[Settlement.arkhai_payments].livemode = false`, and
that the buyer's TEST funding is attributed and sufficient. Configure `[Settlement.arkhai_payments]` with the
TEST service URL, its receipt-signing identity, fee policy, and `livemode =
false`; add `arkhai.payments.v1` to `[Settlement].priority`. Keep `api_key` only
in `[Settlement.arkhai_payments]` in `storefront.secrets.toml`. The pool's selected settlement clause names the
TEST asset, price, payee account, approval window, delivery deadline, and
dispute window. Use the payment authority's current TEST configuration and
its documented asset; do not copy lane-double credentials from development
fixtures. Configure the payment mechanism before selecting it in the pool
override. `pool-override set` replaces that pool's whole override, so retain
every term the new offer needs. Never publish an Alkahest option as TEST unless
its configured chain and token are the approved test deployment.

For the reserved TEST follow-on, this is the supported one-time payment clause
shape for `override.json`. `USD/6`, rate `2.5`, and the timing values mirror the
source fixture's shape only; replace them with the approved TEST authority's
actual asset, rate, seller account, deadline, and minimum dispute window:

```json
{
  "site_id": "california-1",
  "pool_id": "whole-host-california",
  "offering_mode": "bare_metal",
  "settlements": [
    {
      "mechanism": "arkhai.payments.v1",
      "asset": "USD/6",
      "rate": "2.5",
      "per": "hour",
      "mechanism_input": {
        "asset": "USD/6",
        "payee_account": "<TEST_PAYEE_ACCOUNT>",
        "window": "PT5M",
        "delivery_deadline_seconds": 1800,
        "dispute_window_seconds": 604800
      }
    }
  ]
}
```

Capture the current signed listing and accepted deals. Follow the
[pause and status checks](#pause-publication), then set the resource's
`attributes.bare_metal_publication.enabled` to `false` at the site and verify
it there. Keep publication disabled through any restart required by the TEST
payment settings. A publication cycle before you reapply the pause can close
the existing listing while its source is disabled. Repeat the pause and status
checks after startup because the previous pause has cleared. Verify the existing site projection contains the
target pool, then apply and read back the replacement with the loops held.

```bash
bare_metal_storefront pool-override set --file /dev/stdin < override.json
bare_metal_storefront pool-override get --site california-1 \
  --pool whole-host-california --mode bare_metal
```

With the replacement verified, [enable the resource and refresh its
projection](#enable-the-physical-resource-and-refresh). Then repeat
[preview and publication](#preview-and-publish-the-offer) for the replacement. Compare the existing listing with the captured signed record while
the loops are paused. After resume, verify that the signed listing is open
and advertises the approved TEST option before inviting the funded buyer.

```bash
market --config <buyer.toml> bare-metal list --config <buyer.toml>
market --config <buyer.toml> bare-metal show <listing-id> --config <buyer.toml>
market --config <buyer.toml> bare-metal buy <listing-id> \
  --config <buyer.toml> --option-id <test-option-id> \
  --ssh-public-key <tenant-public-key> --duration-seconds <bounded-duration>
market --config <buyer.toml> bare-metal result --run-id <run-id> --config <buyer.toml>
market --config <buyer.toml> bare-metal access --run-id <run-id> --config <buyer.toml>
```

Use only the public tenant key with `buy`; the matching private key stays with
the buyer. Verify the returned host and strict host-key pin before connecting.
The signed listing, accepted TEST receipt, and completed negotiation are
separate observations; a listing alone is not a rental. Keep the introduction
and paid options distinct: an introduction does not reserve capacity or prove
that payment, access, or fulfillment works.

For later recurring Arkhai payments offers, publish only after the payment
authority, seller, and default buyer support the declared treatment. The
storefront must declare `[Settlement.rate_servicing.arkhai_payments]` and
`[pricing].default_max_duration_seconds`; each recurring clause states the
billing period, reserve-ahead interval, account, asset, approval window,
delivery deadline, and dispute window. A clause with
`recurring.payee_notice_seconds` is Spot; without it, it is On-demand. The
buyer is billed per period from prepaid TEST balance. Recurring service
follows verified payment-authority observations: a seller does not infer a stop
from the balance. A pool may optionally set `unconfirmed_funding_seconds` to bound
service past the last verified funded instant when no verified read confirms
further funding or a stop. When the storefront resolves the pool's value as
omitted or `none`, the bound is absent; no default is inferred. The storefront
reads the bound from the deal's pool at first registration. If that projection cannot yet be read, it retries
each servicing cycle; once resolved, the bound stays with the deal. See the
operator handbook's [Pool definitions](operator-handbook.md#pool-definitions) and
[Serving rate deals](operator-handbook.md#serving-rate-deals) for configuration and
handling. The buyer's `market --config <buyer.toml> bare-metal end --run-id
<run-id> --config <buyer.toml>` requests its stop under the accepted terms. For
Spot only, the seller's notice command is
`bare_metal_storefront deals preempt <negotiation-id> --operation-key <stable-key>`;
retry with the same key and do not use it to end an On-demand deal. The buyer
quickstart's [On-demand and spot](buyer-quickstart.md#7-on-demand-and-spot)
section explains reserves, period treatment, and notices. Do not describe a
TEST configuration as safe for LIVE payments.

The stack persists registry, Redis, provisioning, and storefront state in
separate named volumes. Do not treat an HTTP 200 alone as deal readiness:
inspect the storefront health projection and stop if database, fulfillment, or
the configured settlement mechanism is unavailable. Each configured site is
reported separately under `site_projections`, from the projections the storefront
holds and with no call to the site: its resource-pool and capacity-bucket
families each `loaded` (with its revision and digest), `stale` (an earlier
generation kept through a failed poll, with the error), or not yet loaded. A site
that is down is reported there and does not mark the whole storefront degraded.

The storefront refuses to start, naming every problem, when it cannot publish at
all: no `[registry].urls`, or a registry without its `[registry.authorities]`
pin; no enabled `[Settlement]` mechanism; no `[capacity.sites]`, a site bound to
no service peer or to several, or a site URL that is not an origin. It does not
wait for its registry, chains, or site: a registry it cannot reach marks its status
`degraded`, a chain it cannot reach leaves Alkahest unready, and a site it cannot
reach is reported under `site_projections`, its listings held. Missing storefront-wide
terms are not a refusal: a pool whose override and configuration state no positive
maximum lease duration is held and reported instead, and one whose override and
configuration state no settlement clause has its machines refused as
`no_settlement_option`, closing any listing it had open. An Alkahest section that
cannot settle — no `[Chains]` or wallet key, a `[Wallet].address` naming another
account than the key's, or an address book for a chain not under `[Chains]` — leaves
Alkahest unready, its options unpublished, rather than stopping the storefront. A
section listing the `interruptible` release model, which bare metal cannot deliver,
refuses startup, enabled or not. Its administrator's system status
(`get_system_status()` through the canonical storefront client) reports each
lifecycle loop's state and last cycle as `lifecycle`, each settlement mechanism's
readiness and blockers as `settlement`, and as `publication_derivation` each
site's `holds`, `refusals`, and `reports` from the latest publication cycle, each
a reason code with the pool or machine it concerns. A site no cycle has derived
since start is absent from it, and an entry is logged when it first appears and
when it clears, not every cycle.

The storefront publishes on its own. Its projection poller loads every
configured site's projections at startup and every `[capacity].poll_interval`
seconds, and its publication loop runs a cycle every
`[capacity].publication_interval_seconds` and whenever a poll sees a site's
resource-pool generation change, so a machine a site declares is published
without any command. To run or preview one cycle by hand, use
`bare-metal-storefront publish` from the configured operator profile. Add
`--dry-run` to preview. The CLI signs as the storefront's administrator and
calls the running storefront's
`POST /api/v1/admin/lifecycle/publication/run-cycle` (or `.../dry-run`), the
routes the canonical storefront client calls as
`admin_run_lifecycle_cycle("publication")`; it opens no database and prints the
cycle's report as JSON. `publish --abort-all` closes every open listing as its
seller. The storefront runs one cycle at a time, timer and command alike, and
the lifecycle pause holds the loop without stopping trading. Each cycle:

- Reads the resource-pool projection the storefront holds for every configured
  site, calling no site, and derives one listing per Physical Resource from the
  bare-metal view the site projects for it.
- Lists a resource only if its pool advertises `bare_metal` and is enabled, as
  the Resource Pool document above declares, whether the pool is backed or
  unbacked; each listing publishes its pool's `capacity_backing`. The listing's
  region is the pool's `region`; a pool that states none is held and reported as
  `pool_region_missing`, since the compute registry requires a region.
- Publishes each machine's declared hardware as the listing's shape. A machine
  whose declaration cannot be read as one is held and reported with the reason;
  other machines in its pool are unaffected. Correcting a machine's declared
  hardware closes its listing and publishes a successor under the new shape.
- Closes a listing whose capacity declaration is disabled, or whose pool stops
  advertising `bare_metal` or is disabled.
- Closes a backed listing whose machine is leased, and reopens it once the machine
  is free again. An unbacked listing is never judged against availability.
- Refuses a machine whose listing would carry no settlement option, as
  `no_settlement_option` when the configuration rules out every mechanism its
  clauses name, closing its open listing, which reopens under the same identity
  once an option returns. While one of those mechanisms only cannot be reached, its
  chain or service unreachable, the open listing is held instead, as
  `settlement_mechanism_unknown`.
- Treats a Physical Resource moved to another pool as a new listing: the old
  one closes and a new one is published under the new pool.
- Leaves a listing its seller closed as it is.
- Holds, without closing or refreshing, the listings of a site whose projection
  the storefront does not hold or whose projection is malformed, and of a pool
  whose declarations do not resolve. A pool that resolves no maximum lease
  duration publishes with no relative limit. A site that
  stops answering keeps its last generation, reported stale,
  and its listings keep deriving from it. The cycle reports each hold; every other
  site is reconciled as usual.
- Writes every new listing locally before any registry is told of it, records
  each registry's answer, and resends to any registry that missed a publish,
  close, or reopen. A later cycle repairs a registry that was unreachable.

The cycle reports every publish, refresh, reopen, close (with its reason), hold,
refusal, and registry repair. It publishes independent typed
settlement options; it does not manufacture availability or substitute a
different site or resource.

While the configuration has an Alkahest section, enabled or not, it settles with at least one `[Chains.<name>]` and the overlay's `[Wallet].private_key`, since a disabled section still services accepted deals; Alkahest readiness names each one missing. The key's account is the seller's address, so `[Wallet].address` is optional, and one naming another account is a blocker too. With no Alkahest section they must be absent, or the storefront refuses to start. Payments-only startup constructs no wallet, RPC, chain, or Alkahest client, and with Alkahest configured, startup constructs no chain client either: the `alkahest-chain-probe` loop builds each and probes each chain every `[Settlement.alkahest].probe_interval_seconds`, so the storefront starts while a chain is down and its Alkahest listings wait for it. The public `[Settlement]` section contains service, account, and trust settings only. An Alkahest listing advertises the release condition its escrow will use on each chain, the recipient arbiter paying the seller's wallet by default; configured for the interruptible release model, which bare metal cannot deliver, the storefront refuses to start. The runtime composes obligation servicing for Alkahest and contact exchange, and receipt-based settlement and reconciliation for Arkhai payments.

### Restart, recovery, and targeted retirement

Capture existing signed listings and accepted deal IDs before restarting.
If the restart changes eligible supply, pause publication and suppress
that supply at the site before restarting. If you intend to replace the
stored terms, also pause and set the resource's
`attributes.bare_metal_publication.enabled` to `false` at the site before
restarting. A restart clears the old pause. After restart, follow
[Pause and check the lifecycle loops](#pause-and-check-the-lifecycle-loops).
After confirming that the loops are paused, use a fresh `pool-override get`
for the actual site, pool, and mode. For any resource you suppressed before
restart, keep publication disabled until you confirm the terms. A routine
restart can read the stored override with the captured publication flags intact.
Check the [terms precedence](#resolve-settlement-terms) for that scope. Apply
a replacement only when you intend to change the stored terms.
Before writing it, use the signed site client to read
`GET /api/v1/capacity/site-resource-pools` and confirm the live projection
contains the selected pool. Read back the replacement before restoring capacity.
Restore the captured values of the enable flags you temporarily changed for
the restart. For a routine restart, retain the captured flags. Use the
[projection read and refresh checks](#read-and-refresh-the-projection)
for the resulting declaration. Verify the effective terms against the refreshed
projection before repeating [preview and publication](#preview-and-publish-the-offer)
for the resources intended for publication.
Compare existing signed records to their captured state.

For the paid rehearsal, record the buyer's run ID and reservation identity.
If the response is lost before the buyer prints a run ID, use that buyer's same
profile and state directory: `market logs runs` lists run IDs and start times;
inspect each plausible run with `market logs show <run-id> --raw`. Match the
buyer profile and principal, `domain = bare_metal`, the intended `listing_id`,
and the operation time. Do not select `tail` or assume the newest run is the
right one. If no single run matches, keep the operation's outcome unknown and
reconcile the authorized seller, site, and payment records before any new
purchase. The `delivery` command requires an accepted deal context; only read it
for the matching run with its accepted Agreement. If no accepted deal exists or
its identity is ambiguous, keep the outcome unknown instead of retrying.

For a matching accepted deal, read result, access, and live delivery state
independently:

```bash
market --config <buyer.toml> bare-metal result --run-id <run-id> --config <buyer.toml>
market --config <buyer.toml> bare-metal access --run-id <run-id> --config <buyer.toml>
market --config <buyer.toml> bare-metal delivery --run-id <run-id> --config <buyer.toml>
```

`result` and `access` do not provide capacity-release state. `delivery` reads
the buyer's current deal, site reports, authority progress, watchdog status,
and any final funding stop. Connect only to the disclosed host using the pinned
host key, and verify the tenant identity and authorized access. End the rental
through the buyer's bounded recovery command or let the agreed term expire:

```bash
market --config <buyer.toml> bare-metal end --run-id <run-id> \
  --wait-timeout 300 --config <buyer.toml>
market --config <buyer.toml> bare-metal delivery --run-id <run-id> --config <buyer.toml>
```

The `end` response includes end progress, a delivery read, and capacity-release
state. If its bounded wait expires, inspect `delivery` and continue recovery
under the same run before concluding. Verify access revocation by attempting
the same pinned key against the same reachable host. A timeout, unreachable
host, or host-key mismatch is not proof of revocation. Do not close the listing
while a deal or teardown remains recoverable.

To retire one selected listing, capture its signed registry ID and seller
identity, then call the authenticated seller `POST
/api/v1/listings/{listing_id}/close` for that exact ID. Read the same ID back
from the configured registry with `market --config <buyer.toml> bare-metal show <listing-id> --config
<buyer.toml>` and confirm its closed state. Re-read the other captured listings and existing deal
records and confirm they remain unchanged. After an uncertain response, read
the authoritative registry before retrying the same close. Do not use
`bare-metal-storefront publish --abort-all`, which closes every open listing.

### Resetting the storefront database

The bare-metal storefront refuses to start against a database written under a
listing kind it can no longer decode, or one whose reservation table records no
service peer for each reservation's site, and names this section. Accepted
bare-metal state is signed or pinned by content digest, so it is never rewritten
in place, and no decoder for a retired listing kind is kept. The remedy is to
remove the bare-metal deployment and install it fresh:

1. Terminate every active bare-metal lease through the provisioning service's
   lease API, force-releasing any whose teardown cannot complete after
   verifying the node externally. The provisioning service outlives the reset,
   so a lease left active there is orphaned rather than removed.
2. `helm uninstall` the bare-metal release and delete its persistent volume
   claims. Its registry listings go with it only if the registry belongs to
   that release. A registry shared with other services keeps them, and nothing in
   a fresh storefront knows their listing ids; before uninstalling, disable the
   bare-metal capacity declarations at the provisioning service and let one
   publication cycle run (or run `bare-metal-storefront publish`) after the
   storefront's next poll, which closes every listing the storefront tracks once
   its sites report no bare-metal resources.
3. Deploy the upgrade. The provisioning service migrates its own database in
   place. It is shared with VM fulfillment and is never reset.
4. Install the bare-metal release fresh, re-enable its capacity declarations,
   and publish.
5. Discard bare-metal buyer run logs that reference deals made before the
   reset; nothing can decode them afterwards.

This applies only while bare metal is unreleased. A released deployment cannot
drain long-running contracts to patch, so a retired kind must keep a read-only
decoder until nothing references it. The reservation check is a refusal, not an
upgrade: a reservation recorded before reservations named their site's peer cannot
be rebound to one without guessing.

## Release-qualified deal evidence

Once signed registry publication, the buyer contribution, selected-site
authority, settlement authority, and real host are available, inject the E2E
role inputs and run:

```bash
uv run pytest -m e2e_bare_metal_deal -v
```

The scenario drives the installed `market bare-metal` command as it ships. Its
role inputs are the buyer's marketplace credential
(`ARKHAI_E2E_BARE_METAL_MARKETPLACE_CREDENTIAL`), the tenant's SSH private key
(`ARKHAI_E2E_BARE_METAL_SSH_PRIVATE_KEY_FILE`), a known-hosts file pinning the
delivered host's key (`ARKHAI_E2E_BARE_METAL_KNOWN_HOSTS_FILE`), and the registry and
purchase settings under `BARE_METAL`; without any of them it skips, naming it.

It buys through `buy`, then reads the run back with `result`, `access`, and
`end`, each given `--run-id` and the id `buy` printed. Every access attempt is
a fresh SSH process that reads no configuration and checks the host's key strictly
against the pinned file. Teardown repeats `end --run-id` until the lease is
`released`, failing at once on `teardown_failed` and at its bound with the last
state. Revocation is proven only by that pinned host refusing the same key for its
public key afterwards; a refused or timed-out connection, an unreachable host, or a
host-key mismatch fails the scenario instead. A mock job, unit result, Compose
render, health response, or provisioning database row is not substitute evidence.

## Operational rules

### Troubleshooting the published option

- **The listing appears in the wrong registry.** Compare the seller's active
  `[registry].urls` and matching `[registry.authorities]` pins with the buyer's
  configured bare-metal registry URL and authority. Verify the captured listing
  ID with signed read-back from that registry; storefront health alone does not
  prove which registry received it.
- **A recurring option is missing.** Check that
  `[Settlement.rate_servicing.arkhai_payments]` declares the treatment, the
  selected pool override exposes the intended clause, and `[pricing]` has a
  finite `default_max_duration_seconds` (or the override supplies a finite
  `max_duration_seconds`). Publish only after the payment authority and the
  default buyer support the configured treatment.
- **The buyer rejects a duration or the window is too short.** Check the
  signed listing's maximum duration and the selected clause's approval window,
  delivery deadline, and billing period together. The finite maximum must leave
  room for approval, delivery, and a whole period; do not increase the bound
  beyond the host owner's agreed rental and cleanup window.

- Keep Physical Resource, Resource Pool, site, listing, negotiation, and
  fulfillment identities stable through recovery.
- Never provision or reserve a whole host before the accepted settlement
  lifecycle permits it.
- `remove_lease_key`, `lock_user`, and `delete_user` have different blast
  radii. Configure the reclaim policy deliberately for the selected site.
- Teardown releases whole-host access; it is not VM destruction. Collection
  and post-collection lease teardown remain independent of payment reclaim.
- Preserve the storefront and provisioning volumes while a listing,
  negotiation, reservation, fulfillment, or teardown is recoverable.
