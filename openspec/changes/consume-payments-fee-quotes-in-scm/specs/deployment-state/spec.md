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
