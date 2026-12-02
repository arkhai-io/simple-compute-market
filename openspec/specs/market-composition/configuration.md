---
tags: [repository, configuration, deployment]
---

# Combined storefront configuration

How the combined compute-family storefront is built, configured, and deployed, as
this repository's instance of
[`configuration.md`](../../../docs/guidance/engineering/configuration.md) and
[`deployment.md`](../../../docs/guidance/engineering/deployment.md). Its listings'
terms are [`storefront-publication`'s](../storefront-publication/configuration.md#listing-bindings-and-storefront-wide-terms-of-sale).

## Combined compute-family storefront

The storefront image installs the shared `arkhai-core-storefront` shell plus
each enabled domain contribution from staged `.dist` wheels. Public
configuration contains a non-empty `storefront_domains` list; every row names
one contribution, exact offering mode, domain identity, and contract version.
Trusted provisioning authorities remain separately configured site bindings.
The umbrella chart's storefront agent and the VM Compose stack run that image
as one storefront process against one single-writer SQLite volume, however many
rows the list holds; the bare-metal and API-credit storefronts are images,
charts, and stacks of their own. Under
Helm the list is each agent's `config.storefront_domains`, passed through as
written (see
[`DEPLOYMENT_AND_CONFIG.md`, "Storefront agents: pass-through configuration"](../../../docs/development/DEPLOYMENT_AND_CONFIG.md#storefront-agents-pass-through-configuration)).

`storefront_domains` is public routing metadata only. Signing credentials,
provider settings, SSH material, tenant credentials, payment-provider objects,
and private domain results remain in service-owned Secret channels and never enter
ConfigMaps, command arguments, images, or listing bindings.
Startup rejects a contribution that is not installed, duplicate modes or
identities, assertion mismatch, unsupported versions, and incomplete
capabilities. It does not read stored bindings: a record whose binding the
frozen registry cannot resolve fails with a binding error when an operation
next resolves it.

The storefront builds its services for the `vm` registration. A row naming
another installed contribution is validated at startup and reported in system
status, and serves nothing
([market composition architecture, "Frozen storefront registry and executable ownership"](architecture.md#frozen-storefront-registry-and-executable-ownership)).

## What the storefronts share about configuration

`kit/config`, a foundation kit, holds what the storefronts share about their own
configuration, so neither compute storefront depends on the other for it. Its
setting types are `PositiveSeconds`, a positive, finite number of seconds, at
least a microsecond, that can be applied to an instant without leaving
`datetime`'s range, and `SiteAuthorityUrl`, a site authority's HTTP(S) origin,
parsed by the WHATWG URL standard through pydantic and carrying no credentials,
path, query, or fragment. Each is a pydantic annotated type over a plain
function, so an untyped read applies the same rule.

Its values-schema generator turns a storefront's typed configuration models into
the definition its chart's values schema carries. Each storefront passes in its
own sections, settlement registrations, and discovered delivery sinks, so the
kit depends on neither the delivery kit nor a storefront, and each storefront
writes only its own chart's schema with its own drift test
([`chart-render-tests.md`](../../../docs/guidance/repository/chart-render-tests.md)).

## The storefront's time source

Every storefront — VM, bare metal and API credits — reads `[Time] source` from its
`storefront.toml`, `"wall"` when unset or `"injected"`; any other value refuses
startup naming `[Time] source` and the value. The composition root installs the
source through `market_storefront_kit.time_controls` before anything reads the
time. Under `"injected"` the storefront starts frozen at the wall instant it
started, logs that at startup, warns when `[Settlement.arkhai_payments]` declares
`livemode = true`, and mounts `POST /api/v1/admin/time` behind its administrator
authentication; its signed system status carries the time section in either mode.
No chart default, production example or shipped storefront file sets it: only the
lanes' storefront configurations do
([`DEPLOYMENT_AND_CONFIG.md`, "The time source"](../../../docs/development/DEPLOYMENT_AND_CONFIG.md#the-time-source);
[injected time](../injected-time/architecture.md)).
