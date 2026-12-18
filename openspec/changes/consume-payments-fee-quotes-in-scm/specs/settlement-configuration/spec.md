## MODIFIED Requirements

### Requirement: Payments configuration separates accounts and credentials

Arkhai payments registration, typed configuration and owner-scoped client provision MUST live in `kit/arkhai-payments`'s `settlement_config.py`. `[Settlement.arkhai_payments]` MUST hold the trusted service origin, Ed25519 receipt identity, an optional CA bundle path, and the API key either as `api_key`, a secret setting a service states in its secret overlay, or as `api_key_env`, the environment variable a buyer's provider reads; the two MUST be mutually exclusive, and each with `development_auth`. One key resolution MUST serve client construction, readiness and the payments check. When `ca_bundle_path` is set, the payments client MUST verify the service against that bundle alone, without changing the process's trust store. The credential MUST NOT appear in public options, Agreement bytes, run logs, status, or a chart's public configuration. A `dispute_authority` setting MUST be rejected naming `[[Dispute]]`. It MUST hold no fee policy: the service fee is Payments' decision, taken from its signed quote, and no consumer falls back to a configured rate. Until the `fee_bps` compatibility path retires — at the second release after the first release carrying it, by its row in the release handbook's "Compatibility to retire" — a `fee_bps` a seller or buyer still states MUST be accepted, ignored, and reported by readiness and status as ignored; after it retires, a stated `fee_bps` MUST be refused naming its removal. Publication readiness MUST NOT require a fee policy. A storefront's `fee_quote_retention_seconds` MUST configure how long its retained fee quotes are kept after each quote's deadline, as a positive number of seconds or `indefinite`, with `indefinite` the default, and its sweep interval MUST be configurable; it governs only the storefront's evidence, never the fee.

#### Scenario: The retired dispute authority key is set

- **WHEN** a role's configuration sets `[Settlement.arkhai_payments].dispute_authority`
- **THEN** validation fails with a diagnostic naming `[[Dispute]]`

#### Scenario: Credentials stay out of public surfaces

- **WHEN** a storefront or buyer is configured for Arkhai payments
- **THEN** the credential appears in no public option, Agreement, run log, status or public configuration file

#### Scenario: A storefront's key is in its secret overlay

- **WHEN** a storefront's secret overlay states `[Settlement.arkhai_payments].api_key`
- **THEN** its payments client, readiness and payments check authenticate with that key and read no environment variable for it

#### Scenario: Both key forms are set

- **WHEN** a role's payments configuration states both `api_key` and `api_key_env`
- **THEN** validation fails naming both

#### Scenario: A private CA is configured

- **WHEN** a role's payments configuration names a `ca_bundle_path`
- **THEN** its payments client trusts that bundle for the payments service, and the role's other HTTPS clients keep their own trust

#### Scenario: An undeclared mode accepts no live receipt

- **WHEN** a storefront or buyer configured for Arkhai payments does not set `livemode`
- **THEN** it expects test-mode receipts, and a receipt signed with `livemode` true does not verify

#### Scenario: A profile still states the fee

- **WHEN** a storefront's or buyer's `[Settlement.arkhai_payments]` states `fee_bps` before its compatibility path retires
- **THEN** the role starts and publishes, no mandate is derived or checked with that value, and readiness and status report the setting as ignored

#### Scenario: The fee setting has retired

- **WHEN** a role's payments configuration states `fee_bps` after its compatibility path retired
- **THEN** validation fails with a diagnostic naming the setting's removal and that the fee comes from Payments' quote

#### Scenario: Fee quote retention is configured

- **WHEN** a storefront's payments configuration states `fee_quote_retention_seconds` as zero, a negative number, or a value other than a number of seconds or `indefinite`
- **THEN** validation fails naming the setting, and an unstated setting keeps every retained quote

#### Scenario: A seller publishes without a fee

- **WHEN** a seller's payments configuration states the service origin, receipt identity and credential, and no fee
- **THEN** publication readiness reports no fee blocker
