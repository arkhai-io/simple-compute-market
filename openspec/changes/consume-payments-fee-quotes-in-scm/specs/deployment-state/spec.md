## MODIFIED Requirements

### Requirement: Marketplace deployment config contains consumer data only

Arkhai payment consumers MUST use `[Settlement.arkhai_payments]` for trusted service origin, Ed25519 receipt identity, and the owner's API key — a storefront's as `api_key` in its secret overlay, a buyer's as the environment-variable name `api_key_env` its provider reads — and `[[Dispute]]` and `[[DisputeCredential]]` entries for the dispute authorities they offer or accept; registry descriptors may recommend authorities. A marketplace chart's values, a packaged profile, an example and a default MUST NOT state a service fee rate: the fee is the payments service's, taken from its signed quote.

#### Scenario: Payments consumer is rendered

- **WHEN** an operator enables Arkhai payments
- **THEN** only consumer policy and credential references enter marketplace public configuration, a storefront's key reaching it in its secret overlay, while the independently operated payments service owns its ledger and provider roles

#### Scenario: No fee rate is rendered

- **WHEN** a storefront or buyer chart's values, packaged profile or example enabling Arkhai payments is rendered
- **THEN** it states no `fee_bps` or other service fee rate
