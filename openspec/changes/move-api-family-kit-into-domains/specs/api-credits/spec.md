## MODIFIED Requirements

### Requirement: Online bearer consumption
An API gate MUST parse bearer credentials as `<key_id>.<secret>`, verify them through the credits service, and consume a configured fixed amount for each admitted request. Missing or invalid credentials MUST return unauthenticated status, revoked credentials MUST return forbidden status, and exhausted credentials MUST return payment-required status with purchase guidance. Every consumption request MUST carry an idempotency key, and service-side consumption MUST be idempotent per key and idempotency key, so an exact retry of a consume runs again and charges once; a consume whose idempotency key is already recorded for its key, at the amount recorded under it or on a key whose first grant pins no charge, MUST be answered as a duplicate before the key's status is checked, so its retry after a revocation still tells the caller it applied. Optional middleware caching or batching MUST remain subordinate to the credits service as balance authority.

#### Scenario: Key balance is exhausted
- **WHEN** admitted requests consume the final available units and another request arrives
- **THEN** the next request is rejected as payment required without creating a negative authoritative balance

#### Scenario: Consumption request is retried
- **WHEN** a middleware repeats consumption for one key with the same idempotency key
- **THEN** the credits service charges the balance at most once

#### Scenario: A consume is retried after its key was revoked
- **WHEN** a consume applies, its acknowledgement is lost, the key is then revoked, and the consume's exact retry arrives
- **THEN** the credits service answers it as a duplicate, charging nothing, rather than refusing it as revoked

#### Scenario: Consumption omits its idempotency key
- **WHEN** a consumption request carries no idempotency key
- **THEN** the credits service refuses it before charging any balance

### Requirement: API credits composes the api family kit

The API-credits domain MUST compose the `api` family's vocabulary and kit for
every concern the kit owns — the purchase shape, issuance models and digests,
issuance evidence, the authority's key service and ledger, the storefront's
issuance and settlement composition, the negotiation adapters, the quota listing
binding and publication, the buyer flows, the mechanism stages, and the bearer
gate — and MUST retain no domain-local implementation of any of them. Its
runtime behaviour — wire shapes, authentication roles and operation names,
refusal status codes and error bodies, digests, database schema, environment
prefixes and settings keys, and its service's distribution name, image, entry
point, and version response — MUST each be held to a recorded baseline. Its
service and storefront databases MUST be built by the family libraries'
migration chains through `apicredits-service-migrate` and
`apicredits-storefront-migrate`, which adopt a database marketplace 0.3.0 ran
on, and any other non-empty database those chains did not build MUST be
refused. The retirement of the
`arkhai-apicredits-middleware` Python distribution is a package and import
break, not a behaviour change, and every repository consumer of it MUST import
the gate library instead.

#### Scenario: A baseline is diffed

- **WHEN** the service or storefront changes and the recorded baselines — route surface and OpenAPI
  document, authentication roles and operation names, refusal status codes and
  error bodies, environment variables and settings keys, schema, version
  response — are diffed against the service and storefront
- **THEN** every diff is empty

#### Scenario: A database the chain did not build

- **WHEN** a migrate command or an application startup meets a non-empty
  database its chain did not build and marketplace 0.3.0 did not run on
- **THEN** it is refused as unsupported, naming the command, and nothing is
  applied

#### Scenario: A domain-local copy is sought

- **WHEN** the API-credits packages are searched for an issuance client, a
  digest function, a key service, a settlement stage, or a gate of their own
- **THEN** none is found; each is imported from a `domains/api` distribution

#### Scenario: A middleware consumer is sought

- **WHEN** the repository is searched for the `apicredits_middleware` Python
  package or the `arkhai-apicredits-middleware` Python distribution
- **THEN** no consumer remains; the sample app, the service's integration
  tests, the Python conformance runner, the READMEs, the cookbook, the
  workflows, and the Makefiles name the gate library, while the TypeScript and
  Rust gates under `domains/api/gate-ports/` keep their own package
  names
