---
tags: [repository, configuration]
---

# Introduction custody configuration

What a host composing introduction custody configures — the keyset custody encrypts
contacts under, how often it re-encrypts them under the keyset's primary key, and the
retention window it applies — as this repository's instance of
[`configuration.md`](../../../docs/guidance/engineering/configuration.md). What
custody does with them is its [specification](spec.md) and its
[architecture companion](architecture.md). The VM and bare-metal storefronts and the
registry are the hosts composing custody; what a contact-exchange storefront configures
beside it is [`contact-exchange-settlement`'s](../contact-exchange-settlement/configuration.md),
and the registry's settings for it are
[buyer compute RFQs' configuration](../buyer-compute-rfqs/configuration.md).
How an operator rotates the keyset, steps the loops and redacts a restored backup is
the operator handbook's
["Introduction custody on a storefront"](../../../docs/operator-handbook.md#introduction-custody-on-a-storefront).

## The keyset

Custody's keyset is a cleartext Tink AEAD keyset in Tink's JSON keyset format, read
through the keyed-encryption component, which admits only AES-256-GCM keys with
Tink's `TINK` output prefix and an enabled primary key
([`tools/keyset-aead`, "The keysets it admits"](../../../tools/keyset-aead/README.md#the-keysets-it-admits)).
Tinkey's `AES256_GCM` template makes such keys; its `AES256_GCM_RAW` template makes
keys whose ciphertexts name no key, which are refused
([`tools/keyset-aead`, "Editing a keyset with Tinkey"](../../../tools/keyset-aead/README.md#editing-a-keyset-with-tinkey)).
A keyset wrapped by a key management service is not read.

A storefront takes it as `[introduction_custody] keyset` in its Secret overlay,
`storefront.secrets.toml`, as
[`configuration.md`, "Secrets travel in a secret profile or overlay file"](../../../docs/guidance/engineering/configuration.md#secrets-travel-in-a-secret-profile-or-overlay-file)
places a secret. A TOML multi-line literal string holds the JSON as it is:

```toml
# storefront.secrets.toml
[introduction_custody]
keyset = '''{"primaryKeyId": 1524756969, "key": [ … ]}'''
```

The storefront charts' values schemas type `[introduction_custody]` in an agent's
`config` and refuse `keyset` there in any spelling, so the keyset never renders into
the ConfigMap.

A storefront reads the keyset only where it holds introductions: the VM storefront
while contact exchange is enabled, and the bare-metal storefront while a
`[Settlement.contact]` section is configured, enabled or not. It loads the keyset
once, as it composes contact exchange, and refuses to start, before it accepts
requests, on any of three faults. Each message names the setting or the key ids and
never the keyset:

| Fault | Refusal |
|---|---|
| No keyset | `the introduction custody keyset [introduction_custody] keyset is not set` |
| A keyset the component does not admit | `the introduction custody keyset [introduction_custody] keyset is not usable: <reason>`, the reason the component's own message |
| A keyset lacking a key some stored contact names | `stored introduction contacts are encrypted under keys the keyset lacks: <key ids>` |

Only the keyset's enabled keys count as held, so a disabled key some stored contact
names is a missing key. A key no stored contact names may be removed. Redacted
introductions hold no ciphertext, so a keyset need hold no key for them. A changed
keyset takes effect when the storefront restarts. The migration command, in every
mode, decrypts nothing and reads no keyset.

## Re-encryption

| Setting | Default | Meaning |
|---|---|---|
| `[introduction_custody] rekey_interval_seconds` | `3600` | How often the `introduction_rekey` lifecycle loop runs. A positive number of seconds; any other value refuses startup naming the key |

Each cycle re-encrypts, oldest first, up to 100 introductions and held contacts
holding a contact not under the keyset's primary key, writing each only once it
decrypts to the value it replaces. The loop is registered beside the retention sweep,
while the storefront composes contact exchange, and its first cycle runs one
interval after the storefront starts. The setting is public configuration and may
sit in an agent's `config`.

## Retention

Custody applies one retention window, read from the host's running configuration
and never recorded per introduction: a positive number of seconds, or `"indefinite"`,
which deletes nothing. Each sweep cycle deletes up to 1000 introductions past the
window, oldest first, and a host's startup sweep runs cycles until none remains. On
the storefronts the window is `[Settlement.contact] retention_seconds` and the
sweep's cadence `[Settlement.contact] retention_sweep_interval_seconds`, the
seller's contact-exchange settings in
[`contact-exchange-settlement`'s "Contact-exchange retention"](../contact-exchange-settlement/configuration.md#contact-exchange-retention),
which also refuses a zero window.

## The development keysets

Each storefront's keyset in every stack this repository runs is a committed public
development value, the case
[`configuration.md`, "A stack's configuration lives in committed files"](../../../docs/guidance/engineering/configuration.md#a-stacks-configuration-lives-in-committed-files)
gives for a stack run unattended from a clean checkout. The end-to-end lanes run so,
and a storefront composing contact exchange refuses to start without a keyset. Each
keyset sits in its storefront's secret overlay under `dev-env/identities/`
(`bob.storefront.secrets.toml`, `bare-metal.storefront.secrets.toml`,
`alice.storefront.secrets.toml`), one file that the lanes mount, through
`compose.vms-local.yml`, which a local run outside them layers too, and
`compose.bare-metal-local.yml`, and that `make -C helm topology-secrets`
(`helm/scripts/topology-secrets.sh`) copies into the local cluster's runtime Secrets,
`arkhai-bob-runtime` and `arkhai-bare-metal-storefront-runtime`, so each storefront
has one development keyset. No storefront stack reads a gitignored copy of its overlay, so no `.example`
and no generating target exist. Each keyset was generated once with Tink's Python API
and committed
([`dev-env/identities/README.md`, "The introduction custody keysets"](../../../dev-env/identities/README.md#the-introduction-custody-keysets)
lists each one's primary key id and what reads it). Anyone can decrypt what one
encrypts, so a stack holding a real contact never runs with one.

The registry's development keyset is the setting `REGISTRY_INTRODUCTION_CUSTODY_KEYSET` in
one secret profile, `dev-env/registry/config-introduction-custody.env`, the keyset's Tink
JSON on one single-quoted line. Every compose stack running a registry layers that profile
(`ACTIVE_PROFILES=<registry>,introduction-custody`), and `make -C helm topology-secrets`
appends its keyset line to the registry's runtime Secret, `arkhai-registry-runtime`, so every
local registry offering RFQs reads the one development keyset
([`dev-env/identities/README.md`, "The introduction custody keysets"](../../../dev-env/identities/README.md#the-introduction-custody-keysets)
names its primary key id). Like the storefronts', it is public, so a registry holding a real
contact never runs with it.
