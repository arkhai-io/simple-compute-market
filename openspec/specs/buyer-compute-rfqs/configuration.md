---
tags: [repository, configuration]
---

# Buyer compute RFQs configuration

What a registry offering RFQs configures — the switch, introduction custody's keyset and
retention, the RFQ bounds and the workers' intervals — and how the chart and the
repository's stacks give them, as this repository's instance of
[`configuration.md`](../../../docs/guidance/engineering/configuration.md). What the registry
does with them is the capability's [specification](spec.md) and its
[architecture companion](architecture.md). How a deployment gives the registry its settings
— its profile files, its chart's rendered profile, and its secret profile — is
[`deployment-state`'s "Registry profile configuration"](../deployment-state/configuration.md#registry-profile-configuration);
what an operator does with RFQs on a registry is the operator handbook's
["RFQs on a registry"](../../../docs/operator-handbook.md#rfqs-on-a-registry).

## The switch

`REGISTRY_RFQS_ENABLED` turns RFQs on; it is false unless a deployment sets it, so a
registry an operator runs from the service's defaults holds no contact. Off, the registry
reads no keyset and no other RFQ setting has to be valid for RFQs, though each is still
parsed; the descriptor states `{"offered": false}`
([registry discovery's "Registry descriptor configuration"](../registry-discovery/configuration.md#registry-descriptor-configuration)).

The registry chart's `config.rfqsEnabled` renders the setting into the registry's profile and
is `true` by default, so every registry instance of the umbrella release offers RFQs unless its values say otherwise. The chart
passes the value through and mounts nothing for it: the keyset travels in the registry's
secret profile, `secretProfile`, the Secret the chart already mounts for the administrator
key. A release that enables RFQs and whose secret profile carries no keyset renders, and its
registry refuses to start naming `REGISTRY_INTRODUCTION_CUSTODY_KEYSET`; the release sets
`config.rfqsEnabled: false` or adds the keyset
([`chart-render-tests.md`](../../../docs/guidance/repository/chart-render-tests.md) names the
render tests). The operator-facing compose files (`compose/registry.yml`,
`compose/registry.dev.yml`, `core/registry/docker-compose.yml`) keep the service's default.

## Introduction custody

| Setting | Default | Meaning |
|---|---|---|
| `REGISTRY_INTRODUCTION_CUSTODY_KEYSET` | none | Introduction custody's keyset, a cleartext Tink keyset in Tink's JSON format, in the secret profile alone. Read only with RFQs on, when a missing or unusable value refuses the settings naming the setting and never its text; a keyset lacking a key a stored contact names refuses startup naming the key ids. Never shown in the settings' representation |
| `REGISTRY_INTRODUCTION_RETENTION_SECONDS` | 2,592,000 (30 days) | How long an introduction's contacts are kept once revealed, disclosed in the descriptor's `rfqs.retention` and at every reveal. A positive whole number of seconds; `indefinite`, zero, a negative value and a unit suffix are refused naming the setting |

Rotating the keyset — adding a key, promoting it, retiring the old one once
`introduction_rekey` reports no contact under it — is custody's procedure
([introduction custody's "The keyset"](../introduction-custody/configuration.md#the-keyset)),
with the registry's secret profile carrying the edited keyset.

## RFQ bounds and caps

| Setting | Default | Bound |
|---|---|---|
| `REGISTRY_RFQ_MAX_HORIZON_SECONDS` | 7,776,000 (90 days) | At least 2,592,000, the default deadline an RFQ stating none is given; fixes each RFQ's `latest_respond_by` at creation |
| `REGISTRY_RFQ_MAX_OPEN_PER_PRINCIPAL` | 100 | Positive; open RFQs one principal may hold, checked as each is created |
| `REGISTRY_RFQ_MAX_PENDING_RESPONSES_PER_PRINCIPAL` | 100 | Positive; pending responses one principal may hold across RFQs, checked as each is created |
| `REGISTRY_RFQ_RETENTION_SECONDS` | 7,776,000 (90 days) | How long an ended RFQ, its responses and its records are kept before the purge; at least `REGISTRY_INTRODUCTION_RETENTION_SECONDS`, a shorter value refused at startup naming both settings and their values |

The field bounds — the note's 1,000 characters, `regions`' 32 entries, `node_count`,
`term_seconds` — and the default deadline are the registry's, not settings
([architecture, "Bounds, caps and the purge"](architecture.md#bounds-caps-and-the-purge)).

## The workers

| Loop | Interval | Runs |
|---|---|---|
| `rfq_deadline` | `REGISTRY_RFQ_DEADLINE_INTERVAL_SECONDS`, 300 by default, positive | Always: discards the contacts of responses whose RFQ's deadline passed, and purges ended RFQs |
| `introduction_retention` | 3,600 seconds, not configurable | Always: custody's retention sweep |
| `introduction_rekey` | 3,600 seconds, not configurable | With RFQs on: custody's re-encryption under the keyset's primary key |

Each loop's timer waits its interval in real seconds and reads the time of the world from the
process's time source (`TIME_SOURCE`), so under injected time a test moves the clock and steps
a loop through its controls rather than waiting
([injected time](../injected-time/architecture.md)).

## The development keyset

Every stack this repository runs is given RFQs on and a committed public development keyset,
but for its inference registry: each registry profile under `dev-env/registry/` but
`config-inference-registry.env` sets `REGISTRY_RFQS_ENABLED=true`, and every stack's registry
offering RFQs layers the secret profile `dev-env/registry/config-introduction-custody.env`,
which holds `REGISTRY_INTRODUCTION_CUSTODY_KEYSET` and nothing else, after its own
(`ACTIVE_PROFILES=<registry>,introduction-custody`). The inference schema's listing resource
declares a property no RFQ declaration can read, which would refuse the registry's startup with
RFQs on. `make -C helm topology-secrets` appends the
same line to the local cluster's `arkhai-registry-runtime` secret profile, which both local
registry instances read
([introduction custody's "The development keysets"](../introduction-custody/configuration.md#the-development-keysets)).
The keyset is public, so a registry holding a real contact never runs with it.
