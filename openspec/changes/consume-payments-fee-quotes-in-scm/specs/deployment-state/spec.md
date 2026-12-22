## MODIFIED Requirements

### Requirement: Marketplace deployment never owns payment-provider state

Marketplace profiles MAY configure payment-service origin, receipt identity, dispute policy, public account inputs, buyer profile path, and credential references. They MUST NOT set the fee of a payments service that quotes, which is taken from its signed quote; an explicit fee or a service without quotes that a deployment states, and a `fee_bps` a profile still states, are handled as `settlement-configuration`'s "A role may state an explicit fee and a service without quotes" and "Payments configuration separates accounts and credentials" say. They MUST NOT configure or persist Stripe secrets or provider IDs, bank/card data, webhooks, payment-service database/migrations, ledger reconciliation, or cash-provider recovery.

#### Scenario: Marketplace configuration contains a provider secret

- **WHEN** a profile supplies a Stripe key, webhook secret, or provider account identifier
- **THEN** validation rejects it rather than deploying it to a marketplace workload

#### Scenario: A profile states a service fee

- **WHEN** a marketplace profile whose payments service quotes states `fee_bps`
- **THEN** no mandate is derived or checked with it, and the fee of a new checkout is the payments service's quoted fee

### Requirement: Marketplace deployment config contains consumer data only

Arkhai payment consumers MUST use `[Settlement.arkhai_payments]` for trusted service origin, Ed25519 receipt identity, and the owner's API key — a storefront's as `api_key` in its secret overlay, a buyer's as the environment-variable name `api_key_env` its provider reads — and `[[Dispute]]` and `[[DisputeCredential]]` entries for the dispute authorities they offer or accept; registry descriptors may recommend authorities. A marketplace chart's values, a packaged profile, an example and a default MUST NOT state a service fee rate or a payments service without quotes; only a deployment's own configuration may. Documentation of an independent service without quotes MAY show a synthetic rate.

#### Scenario: Payments consumer is rendered

- **WHEN** an operator enables Arkhai payments
- **THEN** only consumer policy and credential references enter marketplace public configuration, a storefront's key reaching it in its secret overlay, while the independently operated payments service owns its ledger and provider roles

#### Scenario: No fee rate is rendered

- **WHEN** a storefront or buyer chart's values, packaged profile or example enabling Arkhai payments is rendered
- **THEN** it states no `fee_bps`, `fee_override_bps` or other service fee rate, and no `fee_quotes = false`

### Requirement: A storefront checks its payments access from its own container

Each storefront CLI MUST offer `check-payments --account <id>`, which loads the storefront's configuration as the running storefront does, reads the named account's balance through the payments kit with the storefront's own key and configured trust, prints one JSON outcome containing no credential, and exits nonzero naming the failing step: configuration, credential, transport, or the service's refusal code. For a payments service that quotes, it MUST also read, with that credential, the quote for a terms hash no mandate has, passing only on the exact `404 quote_not_found` and otherwise, a general `404`, a missing route or an unreadable answer included, failing with the quote read named as the step. For a payments service that quotes it MUST also make the authenticated approval-term limit read, under the same credential and requiring no `fees:read`, passing only on a `200` whose `maxTermSeconds` is a positive integer and otherwise failing with the limit read named as the step. With `fee_quotes = false` it MUST report the quote read and the limit read as not applicable. The storefront charts MUST offer a Helm test that runs it directly, not through the storefront's entrypoint, with the storefront's image, configuration and secrets mounts, identity credential, and CA bundle mount, rendered from the same chart definitions as the storefront Deployment, and without the storefront's data volume, health probes, or network-overlay capabilities and device.

#### Scenario: The storefront can reach its payments service

- **WHEN** an operator or a lane runs `check-payments` for the seller's account in a configured storefront container
- **THEN** it prints an `ok` outcome with the service URL and the account's assets and exits zero

#### Scenario: The storefront does not trust the payments origin

- **WHEN** the storefront's configured CA bundle does not cover the payments service's certificate
- **THEN** the check prints a `failed` outcome naming the transport step and exits nonzero

#### Scenario: The storefront's CA bundle cannot be loaded

- **WHEN** the bundle `ca_bundle_path` names is missing, unreadable, or malformed
- **THEN** the check prints a `failed` outcome naming the configuration step, before any request, and exits nonzero

#### Scenario: A deployment reruns the check

- **WHEN** a deployment runs the storefront chart's Helm test
- **THEN** the check runs with the storefront's image, configuration, secret overlay, credential and CA mount, and mounts no storefront data volume, so it does not depend on where the storefront's volume is attached

#### Scenario: The service serves the quote read

- **WHEN** a quoting storefront's probe is answered the exact `404 quote_not_found`
- **THEN** the quote read passes

#### Scenario: The service does not serve quotes

- **WHEN** the probe is answered by a missing route, a general `404`, another answer or an unreadable one
- **THEN** the check prints a `failed` outcome naming the quote read and exits nonzero

#### Scenario: The storefront's service issues no quotes

- **WHEN** the storefront states `fee_quotes = false`
- **THEN** the check reports the quote read and the limit read as not applicable, and they do not change the result

#### Scenario: The service answers the limit read

- **WHEN** a quoting storefront's limit read is answered `200` with a positive integer `maxTermSeconds`
- **THEN** the limit read passes

#### Scenario: The limit cannot be read by the check

- **WHEN** the limit read is refused, unanswered, answered by a missing route, or answered `200` without a positive integer `maxTermSeconds`
- **THEN** the check prints a `failed` outcome naming the limit read and exits nonzero
