# Listing registry quickstart

How to stand up your own listing registry. Reasons to run one:

- **Curate which sellers can publish and which buyers can query**
  (bearer-token auth, §6).
- **No third-party rate limits.**
- **Custom `filter-spec.yaml`** — the vocabulary for `gpu_model`,
  `region`, etc. is per registry: build an image carrying yours, and name its path in
  the chart's `config.filterSpecPath`.
- **Solo testing** — no fanout.

The registry is a release of its own, on the same cluster as a seller or anywhere
else. Co-location is only deployment
convenience: the registry remains a discovery role, while the storefront
remains the seller's negotiation, settlement, and fulfillment role. See
[`roles.md`](./roles.md) for the role model.

Every `make` command below runs from the root of a checkout of this repository.

## 1. Build the image

```bash
make dist build-registry
```

Builds the repository's wheels, and `arkhai:registry` from them. A local cluster sharing your Docker engine runs it as it
is. For any other, push it to an image registry the cluster pulls from as
`<repository>/arkhai:registry`, and state that repository as `image.repository` in
the values below.

## 2. Configure

Keep your values file, secret file and key in a directory outside the checkout,
`~/compute-registry` here, which the commands below take as `DIR`. With `kubectl` and
`helm` selecting your cluster, deploy into a namespace of its own:

```bash
mkdir -m 700 ~/compute-registry
kubectl create namespace compute-registry
kubectl config set-context --current --namespace compute-registry
```

The registry signs its responses as a marketplace principal of its own. Generate its
key with a storefront's CLI, installed as the operator handbook's
["Administering a storefront from an operator's machine"](operator-handbook.md#administering-a-storefront-from-an-operators-machine)
says:

```bash
make registry-keys DIR=~/compute-registry
```

It writes the key to `~/compute-registry/keys/registry.credential`, in the form the
registry's credential file holds, and prints the principal. A key that exists is kept.

Its secret settings are a profile file in the same directory, `config-secret.env`,
each value from `openssl rand -hex 32`:

```
REGISTRY_ADMIN_API_KEY='<the administrator key>'
REGISTRY_BOOTSTRAP_API_KEY='<the bootstrap key>'
```

- `REGISTRY_ADMIN_API_KEY` — operator-only secret used to mint and revoke
  per-user keys at `/admin/api-keys`.
- `REGISTRY_BOOTSTRAP_API_KEY` — one write-scoped key, seeded when the registry
  starts with no key stored, that a first seller can use until you mint keys. Changing
  it later changes no stored key.

```bash
make registry-secrets DIR=~/compute-registry NAMESPACE=compute-registry
```

It creates the Secret `registry-identity` from the key, under `credential`, and
`registry-secret-profile` from `config-secret.env`, keeping either that exists.

`registry-values.yaml`, for the chart
[`helm/charts/registry`](../helm/charts/registry/values.yaml):

```yaml
identity:
  authority: <authority>                   # a stable name you choose
  principal:
    scheme: ed25519
    identifier: <registry principal>
  credentialSecret:
    name: registry-identity
    key: credential

# Public, in the descriptor every client reads.
descriptor:
  baseUrl: https://registry.example.com    # the URL sellers and buyers use
  displayName: "<display name>"
  operatorIdentity: "<public operator identity>"
  # Where a buyer asks for a read key: required while reads are gated, and refused
  # while they are not.
  accessAcquisitionPointer: "https://example.com/registry-access"

config:
  requireReadApiKey: true
  requireWriteApiKey: true
  rfqsEnabled: false

secretProfile:
  secretName: registry-secret-profile
  profile: secret
```

These values gate reads and writes: a private listing registry where buyers
hold read keys and sellers hold write keys. For a fully public listing registry
(anyone can publish and query) set both to `false`. For an open market — public
discovery, publishing limited to vetted sellers — set only `requireReadApiKey` to
`false`, and hand write keys to sellers. In both, remove
`descriptor.accessAcquisitionPointer`.

Buyers' requests for compute are off here, since serving them needs an encryption
keyset in the secret profile; the operator handbook's
["RFQs on a registry"](operator-handbook.md#rfqs-on-a-registry) turns them on.

## 3. Bring it up

```bash
make registry-install DIR=~/compute-registry NAMESPACE=compute-registry
```

It installs the chart as the release `registry` and waits for it to start.

The registry keeps its database on a volume that outlives `helm uninstall`. Its
Service, `registry`, is reachable only inside the cluster: route your public endpoint
to `registry:8080`, at `descriptor.baseUrl`. After editing the values, run the same
command again, which upgrades the release.

## 4. Wire sellers and buyers

Give sellers and buyers the registry's URL, its authority and its principal: each
pins the principal and verifies every response against it. A storefront's values name
them in its `config`, as the
[seller quickstart](./seller-quickstart.md#the-storefronts-values) does:

```yaml
registry:
  urls:
    - https://registry.example.com
  authorities:
    https://registry.example.com:
      authority: <authority>
      principals:
        - scheme: ed25519
          identifier: <registry principal>
```

A buyer pins it in `buyer.toml`, as the
[buyer quickstart](./buyer-quickstart.md) describes. A storefront in the registry's
own cluster and namespace may name `http://registry:8080` instead.

## 5. Checks

`/health` answers a plain request, and the `/admin` routes one bearing the
administrator key; a market route takes a signed request, which a buyer's or a
storefront's client makes:

```bash
curl -sf https://registry.example.com/health

curl -sf https://registry.example.com/admin/api-keys \
  -H "Authorization: Bearer <the administrator key>"
```

Before the endpoint is routed, reach it through `kubectl port-forward svc/registry
8080`. Once a storefront publishes, `kubectl logs deploy/registry` shows its writes
admitted, each naming the key that granted it. A buyer holding a read key lists what
it can settle with `market listing list`; `--explain` also counts the listings the
registry returned that its settlement configuration rules out.

## 6. Bearer-token auth

The values above gate both reads and writes. To disable auth (a fully public listing
registry) set `config.requireReadApiKey` and `config.requireWriteApiKey` to `false`
and remove `descriptor.accessAcquisitionPointer`.

Flow:

- Admin mints/revokes per-user keys, of scope `read` for buyers or `write` for
  sellers. A write key also satisfies read routes. Mint one with the administrator
  key your `config-secret.env` holds:

  ```bash
  make registry-mint-key DIR=~/compute-registry URL=https://registry.example.com \
    NAME="<who holds it>" SCOPE=write
  ```

  It calls `POST /admin/api-keys`, whose answer, printed, carries the key, once.
- Sellers and buyers send `Authorization: Bearer <api_key>` on every
  request, configured via each side's `[registry.auth]` block. Keys
  must match the URL in `[registry] urls` exactly (scheme, host, port,
  no trailing slash).

In the seller's Secret overlay, `storefront.secrets.toml`, or the buyer's TOML:

```toml
[registry.auth]
"https://registry.example.com" = "<api_key>"
```
