# Sell access to a vLLM server with API credits

This cookbook shows how to sell prepaid access to an OpenAI-compatible
vLLM server with the `api_credits` domain. The seller runs a storefront,
an API-credit ledger service, a gateway protected by API-credit
middleware, and the vLLM model server. A registry remains an independent
discovery role: the seller publishes listings to it, and buyers decide
whether to discover from it.

The flow is:

```text
Seller storefront -> Registry: publish an api_credits listing
Buyer             -> Registry: discover the listing
Buyer             -> Storefront: negotiate and settle escrow
Storefront        -> Credits service: issue a bearer credential
Buyer             -> vLLM gateway: call OpenAI-compatible endpoints
Gateway           -> Credits service: verify and consume credits
Gateway           -> vLLM: proxy authorized requests
```

## When to use this pattern

Use this pattern when the resource being sold is request quota rather
than a machine. The listing describes credits for a named service, such
as `vllm-chat`. Settlement issues a credential with a prepaid balance.
The gateway consumes one or more credits per protected request.

This is different from the VM domain: there is no VM provisioning step.
The seller's resource service is the credits service and the protected
vLLM gateway.

## Prerequisites

- Docker with the Compose v2 plugin.
- Built or published images for:
  - `arkhai:dev-env`
  - `arkhai:registry`
  - `arkhai:apicredits-service`
  - `arkhai:apicredits-storefront`
- A vLLM image. For CPU-only demos, the public CPU image can run a small
  model such as `HuggingFaceTB/SmolLM2-135M-Instruct`; for production,
  use a GPU host and the CUDA vLLM image.
- An EVM chain and Alkahest address config. Local demos commonly use an
  Anvil dev image with contracts already deployed.
- A signing credential, in a file of its own, for each party that signs: the
  registry, the storefront, the credits service and the gateway
  ([Identities](#identities)).

## Services

Run these as separate services even if they share one Compose
project:

- `registry`: a federated listing registry filtered for the
  `api_credits` schema.
- `credits-storefront`: the seller negotiation and settlement surface.
- `credits-service`: the seller-operated key, credit, quota, and
  fulfillment service used by the storefront and gateway.
- `vllm-gateway`: an OpenAI-compatible reverse proxy protected by
  `arkhai-apicredits-middleware`.
- `vllm`: the upstream model server.
- `buyer`: an optional tool container for validating the purchase and
  API-call path from the buyer role.

The storefront, credits service, gateway, and vLLM server are the seller
side. The registry is not part of the seller's settlement authority.

## Identities

Every request between the seller's services is signed, and every answer is
verified against the principals its caller pins. Each service reads its own
credential from a file, and its counterparties' configuration names its public
half:

| Party | Credential file | Named by |
|---|---|---|
| Storefront | `api-credits.eip191` | The credits service, as its `seller` |
| Credits service | `api-credits-service.ed25519` | The storefront, twice: as its credits service and as its capacity site; and the gateway |
| Gateway | `api-credits-gated-app.ed25519` | The credits service, as its `service` |
| Registry | `api-credits-registry.ed25519` | The storefront and the buyer |

The examples use the committed development credentials of
[`dev-env/identities/`](../../dev-env/identities/README.md), copied into
`./secrets`. They are public and must never be used on a public network. A
deployment generates its own and replaces both halves.

## Storefront config

The API-credits storefront needs its identity and administrators, a registry, a
credits service, the capacity site holding its quota, a seed listing, and at
least one complete settlement registration. The credits service holds the quota
here, so `[credits]` and `[capacity.sites.default]` name the same URL and the
same principal; they are stated apart because each is trusted for something
different, and the storefront does not start without either. Alkahest uses a
seller wallet and chain. The local Alkahest demo config,
`config/storefront.credits.toml`, looks like this:

```toml
agent_id = "vllm_seller"
port = 8000
base_url = "http://credits-storefront:8000/"
db_path = "/app/data/credits-storefront.db"

[identity]
scheme = "eip191"
identifier = "0x90f79bf6eb2c4f870365e785982e1f101e93b906"
credential_file = "/var/run/secrets/arkhai/storefront-identity/credential"

# Who may pause, reconcile and administer the storefront. The demo administers
# itself; name an operator's own principal in a deployment.
[identity.administrators.storefront]
principals = [
  { scheme = "eip191", identifier = "0x90f79bf6eb2c4f870365e785982e1f101e93b906" },
]

[chains.anvil]
rpc_url = "ws://anvil:8545"
chain_id = 31337

[settlement]
schema_version = 1
priority = ["alkahest.v1"]

[settlement.alkahest]
enabled = true
# The local Anvil's Alkahest contracts; a chain not named here uses the SDK's
# built-in addresses.
address_books = { anvil = "/app/alkahest_anvil_addresses.json" }

[registry]
urls = ["http://api-credits-registry:8080"]
discovery_timeout = 5.0

[registry.authorities."http://api-credits-registry:8080"]
authority = "api-credits-registry"
identities = [
  { scheme = "ed25519", identifier = "_NUDENxVX6u4cMd0xzoYyQAt10QDI47bfnYnu2lTVho" },
]

# The credits service that issues and administers the buyers' keys.
[credits]
service_url = "http://credits-service:8082"

[credits.expected_authorities]
identities = [
  { scheme = "ed25519", identifier = "MheGyI4OZPRUijPSgdBucxha4zXw5mJ5hSELYon6x_c" },
]

[capacity]
poll_interval = 1
# The site the seed listing's quota is registered at.
seed_site = "default"
# 0 (the shipped default) places no capacity hold before the buyer's
# escrow settles. Holds are not billed, so a buyer can acquire one with
# two signed requests and never settle; leaving them enabled lets a
# single actor hold your entire quota at no cost. Only raise this on a
# deployment whose buyers you trust.
hold_ttl_seconds = 0

# The site holding the quota: the same credits service.
[capacity.sites.default]
url = "http://credits-service:8082"

[capacity.sites.default.expected_authorities]
identities = [
  { scheme = "ed25519", identifier = "MheGyI4OZPRUijPSgdBucxha4zXw5mJ5hSELYon6x_c" },
]

[negotiation]
policies = []

[pricing]
default_min_price = "1"

[seed]
resource_id = "vllm-chat-quota"
total_units = 100
service_name = "vllm-chat"
price_per_token = "1"
token = "0x9fe46736679d2d9a65f0992f2272de9f3c7fa6e0"
chain = "anvil"
base_url = "http://vllm-gateway:8080"
openapi_url = "http://vllm-gateway:8080/openapi.json"
description = "Prepaid OpenAI-compatible vLLM chat credits"
```

The wallet key goes in the storefront's secret overlay,
`secrets/storefront.secrets.toml`, which is layered over that file:

```toml
[wallet]
private_key = "0x7c852118294e51e653712a81e05800f419141751be58f605c371e15141b007a6"
```

For non-local deployments:

- Replace the development credentials, and the principals that name them.
- Replace the dev private key with the seller wallet.
- Replace `chains.anvil` with the target chain, RPC URL, chain ID, and
  Alkahest address config.
- Set `token` to the ERC-20 accepted for payment on that chain.
- Set `base_url` and `openapi_url` to buyer-reachable gateway URLs.

## Credits service config

The credits service signs its answers and admits signed callers once its profile
names its credential and at least one trusted principal. Its profile,
`config/config-vllm.yml`, admits the storefront to issue and administer keys and
to hold quota, and the gateway to spend credits:

```yaml
database_url: "sqlite:////app/data/apicredits.db"
site_signing_key_file: "/run/secrets/arkhai/api-credits-service/credential"

trusted_principals:
  seller:
    - scheme: "eip191"
      identifier: "0x90f79bf6eb2c4f870365e785982e1f101e93b906"
  service:
    - scheme: "ed25519"
      identifier: "w75DsOFODAFDR0gVcITNTSeEvG_SRQU9GyTulF2w7IM"
```

## Compose shape

The registry is a discovery service:

```yaml
api-credits-registry:
  image: ${ARKHAI_REGISTRY_IMAGE:-arkhai:registry}
  environment:
    REGISTRY_FILTER_SPEC_PATH: /app/filter-spec-apicredits.yaml
    REGISTRY_DATABASE_URL: sqlite:////tmp/registry.db
    REGISTRY_AUTHORITY_ID: api-credits-registry
    REGISTRY_AUTHORITY_SCHEME: ed25519
    REGISTRY_AUTHORITY_IDENTIFIER: _NUDENxVX6u4cMd0xzoYyQAt10QDI47bfnYnu2lTVho
    REGISTRY_AUTHORITY_CREDENTIAL_FILE: /run/secrets/arkhai/registry-identity/credential
    REGISTRY_DESCRIPTOR_BASE_URL: http://api-credits-registry:8080
    REGISTRY_DESCRIPTOR_DISPLAY_NAME: vLLM credits registry
    REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY: vLLM credits demo
  volumes:
    - ./secrets/api-credits-registry.ed25519:/run/secrets/arkhai/registry-identity/credential:ro
```

The seller infrastructure contains the storefront, credit ledger,
gateway, and model server:

```yaml
credits-service:
  image: ${ARKHAI_APICREDITS_SERVICE_IMAGE:-arkhai:apicredits-service}
  environment:
    CONFIG_DIRECTORY: /app/config
    ACTIVE_PROFILES: vllm
  volumes:
    - ./config/config-vllm.yml:/app/config/config-vllm.yml:ro
    - ./secrets/api-credits-service.ed25519:/run/secrets/arkhai/api-credits-service/credential:ro
    - credits-service-data:/app/data

credits-storefront:
  image: ${ARKHAI_APICREDITS_STOREFRONT_IMAGE:-arkhai:apicredits-storefront}
  # The storefront refuses a database its migration command has not built.
  command: ["sh", "-c", "apicredits-storefront-migrate && exec apicredits-storefront serve --host 0.0.0.0 --port 8000"]
  environment:
    XDG_CONFIG_HOME: /etc
  volumes:
    - ./config/storefront.credits.toml:/etc/arkhai/storefront.toml:ro
    - ./secrets/storefront.secrets.toml:/etc/arkhai/storefront.secrets.toml:ro
    - ./secrets/api-credits.eip191:/var/run/secrets/arkhai/storefront-identity/credential:ro
    - ./config/alkahest_anvil_addresses.json:/app/alkahest_anvil_addresses.json:ro
    - credits-storefront-data:/app/data

vllm:
  image: ${VLLM_CPU_IMAGE:-public.ecr.aws/q9t5s3a7/vllm-cpu-release-repo:v0.10.2}
  environment:
    VLLM_TARGET_DEVICE: cpu
    VLLM_CPU_KVCACHE_SPACE: "4"
  command:
    - --host
    - 0.0.0.0
    - --port
    - "8000"
    - --model
    - ${VLLM_MODEL:-HuggingFaceTB/SmolLM2-135M-Instruct}
    - --max-model-len
    - ${VLLM_MAX_MODEL_LEN:-1024}

vllm-gateway:
  build:
    context: ./gateway
  environment:
    VLLM_GATE_UPSTREAM_URL: http://vllm:8000
    APICREDITS_MIDDLEWARE_SERVICE_URL: http://credits-service:8082
    # The gateway signs as itself, and accepts the credits service's answers alone.
    APICREDITS_MIDDLEWARE_IDENTITY_CREDENTIAL_FILE: /run/secrets/arkhai/api-credits-gated-app/credential
    APICREDITS_MIDDLEWARE_AUTHORITY_PRINCIPALS: '[{"scheme":"ed25519","identifier":"MheGyI4OZPRUijPSgdBucxha4zXw5mJ5hSELYon6x_c"}]'
    APICREDITS_MIDDLEWARE_AMOUNT_PER_REQUEST: "1"
    APICREDITS_MIDDLEWARE_PURCHASE_SERVICE_NAME: vllm-chat
    APICREDITS_MIDDLEWARE_PURCHASE_STOREFRONT_URL: http://credits-storefront:8000
    APICREDITS_MIDDLEWARE_PURCHASE_REGISTRY_URL: http://api-credits-registry:8080
  volumes:
    - ./secrets/api-credits-gated-app.ed25519:/run/secrets/arkhai/api-credits-gated-app/credential:ro
```

The two databases live on named volumes, declared beside the services:

```yaml
volumes:
  credits-service-data:
  credits-storefront-data:
```

For a GPU host, replace the `vllm` service with the CUDA image and an
NVIDIA device reservation:

```yaml
vllm:
  image: ${VLLM_GPU_IMAGE:-vllm/vllm-openai:latest}
  environment:
    VLLM_TARGET_DEVICE: cuda
  command:
    - --host
    - 0.0.0.0
    - --port
    - "8000"
    - --model
    - ${VLLM_MODEL:-Qwen/Qwen2.5-0.5B-Instruct}
    - --device
    - cuda
  deploy:
    resources:
      reservations:
        devices:
          - driver: nvidia
            count: all
            capabilities: [gpu]
```

## Gateway

The gateway should expose health and model-list endpoints without a
credential, and protect generation endpoints with API credits. The
common protected endpoints are:

- `/v1/chat/completions`
- `/v1/completions`

The middleware verifies the bearer credential against `credits-service`
and consumes `APICREDITS_MIDDLEWARE_AMOUNT_PER_REQUEST` credits before
proxying to vLLM, signing each request as the gateway. Use the Python
middleware with its `signed` extra, `arkhai-apicredits-middleware[signed]`. Keep the gateway's credential inside the seller
network; buyers should only receive issued bearer credentials.

## Buyer validation

A buyer config points at the buyer wallet, chain, and chosen registry, whose
principal it pins. The buyer signs with a profile of its own
([buyer quickstart](../buyer-quickstart.md)):

```toml
[wallet]
address = "0x70997970C51812dc3A010C7d01b50e0d17dc79C8"
private_key = "0x59c6995e998f97a5a0044966f0945389dc9e86dae88c7a8412f4603b6b78690d"

[chains.anvil]
rpc_url = "ws://anvil:8545"

[Settlement]
schema_version = 1
priority = ["alkahest.v1"]

[Settlement.alkahest]
enabled = true
address_books = { anvil = "/config/alkahest_anvil_addresses.json" }

[registry]
urls = ["http://api-credits-registry:8080"]

[registry.authorities."http://api-credits-registry:8080"]
authority = "api-credits-registry"
principals = [{ scheme = "ed25519", identifier = "_NUDENxVX6u4cMd0xzoYyQAt10QDI47bfnYnu2lTVho" }]
```

Run the purchase from a buyer environment:

```bash
market credits buy \
  --quantity 3 \
  --new-key \
  --service-name vllm-chat \
  --chain anvil \
  --max-matches 5 \
  --max-rounds 10 \
  --poll-interval 1.0 \
  --settlement-timeout 300 \
  --expiration 3600 \
  --yes
```



The successful settlement output includes the issued bearer secret. Use
it from the buyer environment when calling the gated vLLM endpoint:

```bash
curl -s http://vllm-gateway:8080/v1/chat/completions \
  -H "Authorization: Bearer $ARKHAI_API_TOKEN_SECRET" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "HuggingFaceTB/SmolLM2-135M-Instruct",
    "messages": [
      {"role": "user", "content": "Say hello from behind an Arkhai API-credit gate."}
    ]
  }'
```

After the purchased balance is spent, protected endpoints should return
`402 insufficient_credits`.

## Operational notes

- The registry can be public, private, or co-located with the seller for
  convenience. Co-location does not make it part of the seller role.
- The credential files and the storefront's secret overlay are
  seller-internal secrets.
- The gateway should only expose the OpenAI-compatible API surface and
  public metadata endpoints to buyers.
- Persist the storefront and credits-service databases, as the named volumes
  here do, and the registry's, which this demo keeps in `/tmp`.
- CPU vLLM is useful for compatibility demos but can be slow,
  especially under emulation. Use a GPU host for realistic throughput.

