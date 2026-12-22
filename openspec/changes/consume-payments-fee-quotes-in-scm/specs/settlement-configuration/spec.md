## MODIFIED Requirements

### Requirement: Payments configuration separates accounts and credentials

Arkhai payments registration, typed configuration and owner-scoped client provision MUST live in `kit/arkhai-payments`'s `settlement_config.py`. `[Settlement.arkhai_payments]` MUST hold the trusted service origin, Ed25519 receipt identity, an optional CA bundle path, and the API key either as `api_key`, a secret setting a service states in its secret overlay, or as `api_key_env`, the environment variable a buyer's provider reads; the two MUST be mutually exclusive, and each with `development_auth`. One key resolution MUST serve client construction, readiness and the payments check. When `ca_bundle_path` is set, the payments client MUST verify the service against that bundle alone, without changing the process's trust store. The credential MUST NOT appear in public options, Agreement bytes, run logs, status, or a chart's public configuration. A `dispute_authority` setting MUST be rejected naming `[[Dispute]]`. The service fee of a payments service that quotes MUST come from its signed quote, and no consumer falls back to a configured rate; a role states a fee of its own only as "A role may state an explicit fee and a service without quotes" says. A `fee_bps` a seller or buyer still states MUST be accepted, ignored, never read as the explicit fee, and reported by readiness and status as ignored; this is a compatibility path, retiring as its row of the release handbook's "Compatibility to retire" states. Publication readiness MUST NOT require a fee for a service that quotes. A storefront's `fee_quote_retention_seconds` MUST configure how long its retained fee quotes are kept after each quote's deadline, as a positive number of seconds or `indefinite`, with `indefinite` the default, and its sweep interval MUST be configurable; it governs only the storefront's evidence, never the fee.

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

- **WHEN** a storefront's or buyer's `[Settlement.arkhai_payments]` states `fee_bps`
- **THEN** the role starts and publishes, no mandate is derived or checked with that value, and readiness and status report the setting as ignored

#### Scenario: Fee quote retention is configured

- **WHEN** a storefront's payments configuration states `fee_quote_retention_seconds` as zero, a negative number, or a value other than a number of seconds or `indefinite`
- **THEN** validation fails naming the setting, and an unstated setting keeps every retained quote

#### Scenario: A seller publishes without a fee

- **WHEN** a seller's payments configuration states the service origin, receipt identity and credential, and no fee
- **THEN** publication readiness reports no fee blocker

## ADDED Requirements

### Requirement: A role may state an explicit fee and a service without quotes

`[Settlement.arkhai_payments]` MUST accept, for sellers and buyers, an optional `fee_override_bps`, an integer from 0 to 10000, and a boolean `fee_quotes`, `true` by default. `fee_override_bps` MUST be unset by default, and no default fee exists. With a service that quotes it MUST act only as the expected fee of a new booking, never replacing the quoted fee, forcing it or being fallen back to; with `fee_quotes = false` a seller's MUST be the fee, and a buyer's, which stays optional, the fee it requires of the seller's mandate. `fee_quotes = false` MUST be read only as the operator's explicit assertion that the configured service issues no quotes, and a role MUST NOT infer it from an error, a missing quote, a missing route or a stated fee. With `fee_quotes = false` and no `fee_override_bps`, a seller's publication readiness MUST report the configuration blocker `arkhai_payments.fee_policy_missing` naming `fee_override_bps`, even where `fee_bps` is stated, and accepted deals MUST stay serviceable. Readiness and status MUST report `fee_quotes = false`. Neither setting MUST be a settlement clause input, a pool hint, a pool override or a published option term.

#### Scenario: Neither setting is stated

- **WHEN** a role's payments configuration states neither setting
- **THEN** the service is one that quotes, no expected fee is stated, and readiness reports no fee blocker

#### Scenario: A service without quotes has no fee

- **WHEN** a seller states `fee_quotes = false` and `fee_bps` but no `fee_override_bps`
- **THEN** readiness blocks new payments listings naming `fee_override_bps`, and accepted deals are still serviced

#### Scenario: A buyer of a service without quotes states no fee

- **WHEN** a buyer states `fee_quotes = false` and no `fee_override_bps`
- **THEN** its configuration is valid and its readiness reports no fee blocker

#### Scenario: A stated fee does not change the mode

- **WHEN** a role states `fee_override_bps` and not `fee_quotes`
- **THEN** the service is still one that quotes, and the stated fee is only an expectation

#### Scenario: A fee outside its range is stated

- **WHEN** `fee_override_bps` is negative, above 10000 or not an integer
- **THEN** validation fails naming the setting

### Requirement: A payments option's approval term stays within the provider's limit

When a storefront publishes new `arkhai.payments.v1` options with a payments service that quotes, it MUST read that service's approval-term limit, `GET /fee-quote-limits`, authenticated as the payee under the permission quote creation uses, and MUST accept only a `200` whose `maxTermSeconds` is a positive integer; it MUST NOT apply a configured limit or keep one as a copy. With `fee_quotes = false`, `approval_validity_max_seconds`, a positive integer, 604800 by default, MUST state the limit, and publication MUST make no limit request; a role whose service quotes MUST accept a stated value, ignore it and report it ignored. When an option's approval term, under either of its names, exceeds the limit, once or recurring, publication MUST refuse that option alone, reporting `approval_term_exceeds_provider_limit` with both values through a mechanism-neutral option refusal, while every other option publishes, in each storefront. It MUST NOT shorten the term. When the limit cannot be read or verified, whatever the cause, publication MUST derive no option of that service, MUST treat the mechanism as unknown rather than ruled out by configuration, as `storefront-publication` requires of an unknown mechanism, and MUST report `approval_term_limit_unavailable` with the mechanism and the kind of failure, and no credential. It MUST NOT close or withdraw a listing for that failure, and MUST NOT keep an earlier limit or option to publish in its place. Settlement readiness MUST contact no service for the limit. The limit MUST bound the approval term only: never a rental's duration, a rate part's maximum term, a delivery deadline or a dispute window. It MUST NOT be applied to an accepted deal, a recovery, a running negotiation, another mechanism's option or a contact-only listing.

#### Scenario: A quoting service states its limit

- **WHEN** the payments service states a limit of seven days and a clause states an approval term of eight
- **THEN** that option is not published, the storefront reports `approval_term_exceeds_provider_limit` naming both values, and the candidate's other options publish

#### Scenario: An approval term equals the limit

- **WHEN** a clause's approval term is exactly the limit
- **THEN** the option is published with the term unchanged

#### Scenario: A long rental has a short approval term

- **WHEN** a recurring option states a ten-minute approval term and a maximum term of ninety days
- **THEN** the limit does not refuse it

#### Scenario: The limit cannot be read

- **WHEN** the limit request fails, or answers anything but a `200` with a positive integer `maxTermSeconds`
- **THEN** no option of that service is derived, no listing is closed for it, the failure is reported as `approval_term_limit_unavailable`, and other mechanisms and contact-only listings publish

#### Scenario: The limit read is refused

- **WHEN** the limit request is answered `401`, `403` or `404`
- **THEN** the mechanism is unknown, not ruled out, and the report names the kind of failure

#### Scenario: A service without quotes has no limit route

- **WHEN** a storefront states `fee_quotes = false` and no limit
- **THEN** publication applies 604800 seconds and requests no limit

#### Scenario: The limit is lowered under an accepted deal

- **WHEN** the limit falls below the approval term of a deal already accepted
- **THEN** the deal keeps its terms and is serviced as before

#### Scenario: The configured limit is not a positive integer

- **WHEN** `approval_validity_max_seconds` is zero, negative or not an integer
- **THEN** validation fails naming the setting

### Requirement: The payments check reports the fee schedule as advice

A storefront's `check-payments` MAY read the payments service's fee schedule and report its applicable rate, a pending change, and a conflict of either with the role's explicit fee. When the schedule cannot be read, for want of permission or any other reason, the check MUST report it as unknown. Neither the schedule nor its absence MUST change the check's result, and publication readiness, quoting, acceptance and approval MUST NOT read it.

#### Scenario: The credential cannot read the schedule

- **WHEN** the storefront's credential lacks the schedule's permission
- **THEN** the check reports the schedule as unknown with its result unchanged, and paid checkouts proceed

#### Scenario: A pending change conflicts with the explicit fee

- **WHEN** the schedule is read and its pending rate differs from the storefront's explicit fee
- **THEN** the check reports the coming conflict with its result unchanged
