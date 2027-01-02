---
tags: [repository, configuration]
---

# Registry configuration

What the registry's descriptor settings mean and how the umbrella chart instantiates
the registry, as this repository's instance of
[`configuration.md`](../../../docs/guidance/engineering/configuration.md). How a
deployment gives the registry its settings — its profile files, its chart's rendered
profile, and its secret profile — is
[`deployment-state`'s "Registry profile configuration"](../deployment-state/configuration.md#registry-profile-configuration).

## Registry descriptor configuration

The public descriptor fields are `REGISTRY_DESCRIPTOR_BASE_URL`,
`REGISTRY_DESCRIPTOR_DISPLAY_NAME`, and `REGISTRY_DESCRIPTOR_OPERATOR_IDENTITY`,
the chart's `descriptor.baseUrl`, `displayName` and `operatorIdentity`. When
`REGISTRY_REQUIRE_READ_API_KEY=true`, the deployment must also set
`REGISTRY_DESCRIPTOR_ACCESS_ACQUISITION_POINTER`; a public registry must omit
that pointer. Startup rejects missing fields and either posture mismatch.

These values are public operator assertions. The service derives the
descriptor's authority principal from the credential-backed active signer and
derives its schema identity from the loaded filter specification. Helm keeps
the descriptor values in ordinary values while mounting the signer credential
from a Secret. Compose profiles likewise carry public descriptor values beside
public identity pins, and the overlays keep signer credentials in service-owned
file mounts.

An operator may also supply `REGISTRY_DESCRIPTOR_RECOMMENDED_DISPUTE_AUTHORITIES`
(a JSON array), or Helm `descriptor.recommendedDisputeAuthorities`. Each item has
an authority's full identity, interface-owned `params`, and an `advertisement`
copy as described under
[`settlement-configuration`'s "Dispute authority preferences"](../settlement-configuration/configuration.md#dispute-authority-preferences).
An item may also state the entry's `rule_system`, `dispute_window_seconds` and
`case_hold_max_seconds`, which the sellers and buyers taking the recommendation then
take with it; startup refuses an item the entry model refuses, and the descriptor
serves only the keys an item states. The authority refuses no rule system's name, and
the registry never reads the authority, so an operator copies the name from
`rule_systems` in the authority's public description
([operator handbook, "Naming a rule system"](../../../docs/operator-handbook.md#naming-a-rule-system)).
The signed descriptor exposes them in preference order as
`recommendedDisputeAuthorities`; an empty or unconfigured list is omitted.
No registry code or chart ships an authority. Recommendations are public
operator assertions, not credentials and not an instruction to override a role's
local policy. Roles verify the descriptor under that registry URL's configured
identity pins before using it.

The descriptor's `rfqs` is built from configuration the registry already reads, so no
descriptor setting states it: `REGISTRY_RFQS_ENABLED` fixes `offered`, and with RFQs
on `retention` is introduction custody's disclosure of
`REGISTRY_INTRODUCTION_RETENTION_SECONDS`. Those settings, and the rest of the RFQ
settings, are [buyer compute RFQs' configuration](../buyer-compute-rfqs/configuration.md).

The umbrella chart enables the compute registry by default and keeps the
`api-credits-registry` alias disabled. Enabling the alias instantiates the same
schema-opaque registry chart a second time. The compute instance selects
`/app/filter-spec.yaml` (`compute.market`); the API-credits instance selects
`/app/filter-spec-apicredits.yaml` (`api_credits`). Both specifications are
packaged in the registry image, but each process loads exactly one. Identity,
credential Secret, descriptor, `secretProfile`, Service, and PVC values are
instance-local. `global.registryIdentity` configures
the compute storefront's trust pin and does not constrain the alias signer.

## Account issuers

`REGISTRY_ACCOUNT_ISSUERS` pins the account services whose account certificates the
registry's admission core authenticates
([A registry pins the keys of the account issuers it trusts](spec.md#requirement-a-registry-pins-the-keys-of-the-account-issuers-it-trusts);
[marketplace identity, "Account certificates"](../marketplace-identity/architecture.md#account-certificates)).
It is a JSON list, empty when unset, so by default the registry trusts no issuer and
refuses every certificate:

```
REGISTRY_ACCOUNT_ISSUERS='[{
  "issuer": "https://accounts.example.net",
  "audience": "urn:arkhai:market",
  "keys": [{"kty": "OKP", "crv": "Ed25519", "kid": "2026-12-a", "x": "11qYAYKxCrfVS_7TyWQHOg7hcvPapiMlrwIaaPcHURo"}],
  "max_lifetime_seconds": 3600
}]'
```

Each entry names an `https` issuer, the audience its certificates carry, its Ed25519
public keys as JWKs each with a `kid`, and an optional integer `max_lifetime_seconds`
of at least 2100 — the 30-minute issuance plus the default 300-second request skew,
for an issuer whose clock runs ahead — 3600 when absent. Startup refuses, naming
`REGISTRY_ACCOUNT_ISSUERS`, the entry's position and its issuer, a malformed entry or
an unknown member, a duplicate issuer, an issuer whose scheme is not `https`, a key
that is not an Ed25519 JWK or has no `kid`, a `kid` repeated within the entry, and a
bound that is not an integer of at least 2100; it refuses a value that is not a list,
and more than 64 entries, the most a descriptor states (`market_core.MAX_ACCOUNT_ISSUERS`).
The registry binds the issuers to its admission core at startup, with its signer, and
states their URLs in the descriptor's `accountIssuers`.

The keys are public configuration, in the registry's profile and the chart's values,
never in a Secret: the registry trusts a key because its own configuration names it
([`messaging.md`, "Trust comes from configured public keys"](../../../docs/guidance/engineering/messaging.md#trust-comes-from-configured-public-keys)),
and verifies every certificate offline, never against a key set fetched from the
issuer's `jwks_uri`, which would let the issuer change what the registry trusts
without its configuration changing. The registry trusts exactly the keys its
configuration lists, so rotating an issuer's key and removing a compromised one are
edits to that list
([`spec.md`, "A registry pins the keys of the account issuers it trusts"](spec.md#requirement-a-registry-pins-the-keys-of-the-account-issuers-it-trusts));
the operator's task is
[the operator handbook, "Registry account issuers"](../../../docs/operator-handbook.md#registry-account-issuers).

The registry chart renders the setting into its ConfigMap's profile from
`config.accountIssuers`, a map from each issuer URL to its entry without `issuer`,
default `{}`, as one JSON list sorted by URL, each key becoming its entry's `issuer`
and a `null` entry left out, so an overlay changes or removes one issuer
([`helm.md`, "Key a value that overlays change per entry; do not list it"](../../../docs/guidance/engineering/helm.md#key-a-value-that-overlays-change-per-entry-do-not-list-it)):

```yaml
registry:
  config:
    accountIssuers:
      "https://accounts.example.net":
        audience: "urn:arkhai:market"
        keys:
          - {kty: OKP, crv: Ed25519, kid: "2026-12-a", x: "<the issuer's public key>"}
```

The chart's values schema leaves the entries untyped, since the chart passes them
through and the registry refuses at startup what it does not accept
([`helm.md`, "A chart's values schema types the chart's own values"](../../../docs/guidance/engineering/helm.md#a-charts-values-schema-types-the-charts-own-values)).
Only the VM lane's registries pin an issuer, the account double's, through the
profile `dev-env/registry/config-account-lane.env`.

## The registry's time source

The registry reads `TIME_SOURCE`, `"wall"` when unset or `"injected"`; any other
value refuses startup, naming the setting and the value. Under `"injected"` it
starts frozen at the wall instant it started, logs that at startup, and mounts
`POST /admin/time` beside `/admin/api-keys`, behind the same administrator bearer
key, `REGISTRY_ADMIN_API_KEY`; `GET /admin/status`, behind that key too, reports
the time section in either mode. Publisher authentication and listing decisions
read that source. No chart default or example values file sets it; only the lanes' registry profile, `dev-env/registry/config-payments-lane.env`,
does ([injected time](../injected-time/architecture.md)).
