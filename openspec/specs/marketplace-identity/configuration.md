---
tags: [repository, configuration]
---

# Marketplace identity configuration

How services and buyers configure their marketplace identities, as this repository's
instance of [`configuration.md`](../../../docs/guidance/engineering/configuration.md).
The services' signing credential, a file their configuration names
("[The signing credential file](#the-signing-credential-file)"), is the exception to
its secrets rule that
[`AGENTS.md`, "Exceptions to shared guidance"](../../../AGENTS.md#exceptions-to-shared-guidance)
declares.

Services configure canonical public principals and trust pins in ordinary
configuration, with service-owned credentials supplied through their Secret
boundary. Buyers are different because they require durable local lifecycle:
public buyer TOML references `[BuyerProfile].store_path`, while the versioned
XDG data store holds stable profile UUIDs, canonical principal history,
redacted credential references, selection, lifecycle, and authority-scoped
opaque payer bindings.

Buyer providers are exact: OS keyring, an absolute owner-only regular secret
file, or one explicitly named environment variable. There is no fallback.
Profile metadata, run state, public config, and provider secrets use separate
mounts. Compose/Helm set `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, and
`XDG_STATE_HOME`, persist the profile directory, and mount the selected
credential only into the buyer process. Invalid owner/mode, symlink, missing
secret, unsupported store version, or principal mismatch fails before buyer
work.

Ed25519 is the wallet-free default. Optional EIP-191 wallet/RPC/chain inputs are
separate mechanism resources and never determine profile selection. ConfigMaps,
arguments, image layers, run logs, evidence, output, and examples contain no
resolved signing value.

## The signing credential file

Each storefront, the provisioning service and each registry reads its own signing
credential from a file its configuration names, through the kit reader
`market_identity.credential_file`:

| Service | Setting | Mounted by its chart and its development stack at |
|---|---|---|
| VM, bare-metal and API-credit storefronts | `[Identity] credential_file` | `/var/run/secrets/arkhai/storefront-identity/credential` |
| Provisioning service | `identity.credential_file` (`PROVISIONING_IDENTITY__CREDENTIAL_FILE`) | `/var/run/secrets/arkhai/provisioning-identity/credential` |
| Registry | `REGISTRY_AUTHORITY_CREDENTIAL_FILE` | `/var/run/secrets/arkhai/registry-identity/credential` under its chart, `/run/secrets/arkhai/registry-identity/credential` under Compose |

The file holds the credential alone, as its scheme encodes it — unpadded
base64url for `ed25519`, hexadecimal for `eip191` — with surrounding whitespace
ignored, so it carries no comment. The service reads it once, at startup, to
build its signer, and refuses to start, naming the path and the configured
principal and never the file's content, when the file is missing, unreadable or
empty, when its credential cannot be read in the principal's scheme, or when it
signs as any other principal. The path is read plainly, with no owner or mode
check, since a Kubernetes Secret volume is root-owned and mounted read-only into a
process running as another user; an operator's own credential keeps the strict
owner-only `secret_file.v1` provider.

The loader reads the setting as a path only: the credential never enters
settings, a configuration dump, or a log. A storefront or provisioning service
whose environment sets the retired `ARKHAI_IDENTITY_CREDENTIAL` refuses to start,
naming `credential_file` and never the variable's value. The charts keep the
credential in the Secret `identity.credentialSecret.{name,key}` names, mount it
read-only at the path above, and render that path into the configuration: the
storefront charts refuse a stated path that differs, and the provisioning chart's
values schema refuses any stated path. A bare-metal storefront's in-pod command
line signs from the same `[Identity] credential_file`.

## Account login

The buyer's TOML names the account service `market login` signs in to in `[Account]`
([`architecture.md`, "Account login and the account service"](architecture.md#account-login-and-the-account-service)):

```toml
[Account]
issuer = "https://accounts.example.net"
client_id = "arkhai-market-cli"
# ca_bundle_path = "/etc/arkhai/account-ca.pem"
```

| Setting | Value | Meaning |
|---|---|---|
| `issuer` | An `https` URL naming a host | The account service, whose RFC 8414 metadata login reads and whose `issuer` must equal it exactly |
| `client_id` | A non-empty string | The CLI's OAuth public client at that service |
| `ca_bundle_path` | An absolute path, optional | A CA bundle the login client trusts in place of the system's default roots; nothing else reads it |

`market login`, a certificate refresh and `market logout` read `[Account]`; a missing
issuer, one whose scheme is not `https`, a missing `client_id`, a relative bundle path
or a bundle that cannot be loaded refuses before any request, naming the setting. No
setting admits plain HTTP. `market logout --local` needs no `[Account]`. A profile is
bound to the issuer it logged in to, and a refresh with `[Account]` naming another
issuer obtains no certificate. The issuer is never taken from a registry. Login writes
the key and the refresh token through the profile's provider — the keyring, or with
`--credential-file PATH` a secret file `PATH` and `PATH.session` — and refuses the
environment provider; the certificate cache is under `XDG_STATE_HOME`. The lanes' buyer
configuration names the account double, `https://account-double:8443`, with the lane CA
as its `ca_bundle_path`.

## Signed request admission settings

Every authority composes the admission core's settings
(`market_authenticated_requests.AuthenticatedRequestsSettings`) as its
`authenticated_requests` section; what they bound is
[`architecture.md`, "The bounds of replay state"](architecture.md#the-bounds-of-replay-state).

| Setting | Value | Meaning |
|---|---|---|
| `authenticated_requests.recorded_outcome_retention_seconds` | Positive integer, 86400 when absent | How long, from a request's origin, an exact retry of a `RECORDED` route is answered with its outcome; after it, a signed 410 `exact_retry_expired` |
| `authenticated_requests.replay_prune_interval_seconds` | Positive integer, 86400 when absent | The time between sweeps of expired replay rows, after the sweep at startup |

Any other value, or a key the section does not have, refuses startup naming the
key. Each authority reads them where its other settings live:

| Authority | Where it reads them | Helm values |
|---|---|---|
| Registry | Its profile env file or environment, `AUTHENTICATED_REQUESTS__RECORDED_OUTCOME_RETENTION_SECONDS` and `AUTHENTICATED_REQUESTS__REPLAY_PRUNE_INTERVAL_SECONDS` | `config.authenticatedRequests.recordedOutcomeRetentionSeconds` and `.replayPruneIntervalSeconds` in the registry chart, rendered into its ConfigMap only where stated |
| Provisioning service | Its layered settings, or `PROVISIONING_AUTHENTICATED_REQUESTS__…` | `config.authenticated_requests` in the provisioning chart, rendered into its profile only where stated |
| API-credits service | Its layered settings, or `APICREDITS_AUTHENTICATED_REQUESTS__…` | None; it has no chart |
| VM, bare-metal and API-credit storefronts | The `[authenticated_requests]` section of the storefront's settings, its keys in any letter case | An agent's `config.authenticated_requests` in the storefront chart, and `config.authenticated_requests` in the bare-metal-storefront chart, each key in any letter case |

The charts' values schemas, and the umbrella chart's under `helm/`, admit each key
only as a positive integer; an unset key leaves the authority's default in force.
