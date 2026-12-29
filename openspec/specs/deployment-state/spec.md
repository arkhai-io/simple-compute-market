# Deployment and State Specification

## Purpose

Define service topology, persistence ownership, migration execution, packaging, and rollout compatibility.

## Requirements

### Requirement: Marketplace deployment never owns payment-provider state

Marketplace profiles MAY configure payment-service origin, receipt identity, fee/dispute policy, public account inputs, buyer profile path, and credential references. They MUST NOT configure or persist Stripe secrets or provider IDs, bank/card data, webhooks, payment-service database/migrations, ledger reconciliation, or cash-provider recovery.

#### Scenario: Marketplace configuration contains a provider secret

- **WHEN** a profile supplies a Stripe key, webhook secret, or provider account identifier
- **THEN** validation rejects it rather than deploying it to a marketplace workload

### Requirement: Role-separated deployment
Production topology MUST support independently operated registries, seller storefront/provisioning stacks, and ephemeral or long-running buyers; the local Anvil environment MUST remain a development-only fixture.

#### Scenario: Provider joins an existing market
- **WHEN** a provider deploys its node
- **THEN** it can point at an externally operated registry instead of requiring a private registry instance

### Requirement: Schema-isolated registry composition

One Helm release MAY compose multiple registry instances by aliasing the same
registry service. Each enabled instance MUST select exactly one filter
specification and MUST have independent authority identity, credential Secret,
descriptor, authentication, Service, persistence, and workload coordinates.
Disabling an optional instance MUST emit no resource for that instance and MUST
preserve the existing compute-registry render.

The compute-family instance MUST select its filter specification by the schema
identity naming the family rather than one domain within it, since that
specification carries bare-metal, virtual-machine, and container listings alike. A
deployment MUST NOT select the retired single-domain identity, and because buyer
commands declare the schema identity they understand, a registry and the buyers
querying it MUST move together.

#### Scenario: Compute and API-credit registries are enabled

- **WHEN** an operator enables compute and API-credit registry instances with
  their respective filter specifications
- **THEN** Helm renders two independently named registry workloads, Services,
  PVCs, signer Secret references, descriptors, and schema paths

#### Scenario: API-credit registry is disabled

- **WHEN** an operator renders the default umbrella values
- **THEN** only the existing compute registry resources are emitted and they
  select the `compute.market` filter specification

#### Scenario: Registry identities differ

- **WHEN** two registry aliases configure different authority principals
- **THEN** each registry process uses its own identity and credential Secret
  without requiring either to equal an umbrella-global identity

### Requirement: Explicit persistence ownership
Each service MUST own its database and migration history; cross-service identifiers MUST cross APIs/events rather than relational foreign keys between service databases.

#### Scenario: A deal crosses a service boundary
- **WHEN** storefront settlement invokes provisioning
- **THEN** correlation identifiers cross the API while provisioning retains ownership of its allocation records

### Requirement: Service-owned migration history
Each stateful service — compute provisioning, the VM storefront, the bare-metal storefront, the API-credit storefront, the API-credit service, and the registry — MUST run and record its own ordered migration chain against its owned database through its packaged migration command, before its application starts, and MUST NOT apply migrations in-process. Its application startup MUST check its database without issuing DDL and MUST refuse a database that is absent, behind its chain, ahead of its chain, or below its supported baseline, naming the migration command and the migration IDs that differ. A database is compatible only when its recorded migrations are exactly its chain's. A database is ahead only when it records its chain's baselines and a migration its chain does not list, or, for the registry, when its one recorded revision is neither in its chain nor a revision of its history at or before its floor revision, since only an image newer than this one leaves such a ledger. The migration command MUST receive only its database location and log level and MUST NOT read operational configuration; configuration-driven seeding belongs to runtime initialization, after the startup check passes.

#### Scenario: Database initialization is repeated
- **WHEN** a service's migration command runs against a database whose migrations are already applied
- **THEN** it leaves the schema at the same current version without duplicate schema changes or duplicated rows

#### Scenario: Provisioning deployment has pending migrations
- **WHEN** a provisioning pod is created with an older owned database
- **THEN** its migration init container applies the ordered migration chain before the application container starts

#### Scenario: Provisioning application sees schema drift
- **WHEN** the application process starts against a database missing the latest known migration
- **THEN** startup fails with an actionable schema-drift error and does not mutate the schema

#### Scenario: A service has no separate deployment step for migrations
- **WHEN** a stateful service has no Kubernetes chart, such as the API-credit service, which runs only under Compose
- **THEN** its migration command still runs before its application, as the command followed by the application in one container, and its application refuses a database behind its chain rather than migrating in-process

#### Scenario: Provisioning migration runs under different configuration
- **WHEN** the provisioning migration runs against the same database under two configurations that differ in playbooks, host defaults, or pool and seed documents
- **THEN** both runs produce the same schema and the same rows

#### Scenario: A deployment has pending migrations
- **WHEN** a service is deployed over an older owned database
- **THEN** its migration phase applies the pending migrations before the application process starts

#### Scenario: Application sees a database behind its chain
- **WHEN** the application process starts against a database missing migrations its chain lists
- **THEN** startup fails without mutating the schema, naming the migration command and each pending migration ID

#### Scenario: Application sees a database ahead of its chain
- **WHEN** the application process starts against a database recording its chain's baselines and a migration its chain does not list, such as after an image rollback over a migrated database, whether or not it also lacks migrations its chain lists
- **THEN** startup fails without mutating the schema, reporting the database ahead and naming each unknown migration ID and each pending one, and recovery is restoring the pre-upgrade backup or rolling forward

#### Scenario: The migration command meets an unknown migration
- **WHEN** a service's migration command runs against a database recording its chain's baselines and a migration its chain does not list
- **THEN** it applies nothing, changes nothing, and exits unsuccessfully reporting the database ahead with its unknown and pending migration IDs

#### Scenario: Application finds no database
- **WHEN** the application process starts and its database file does not exist or records no migrations
- **THEN** startup fails naming the migration command and creates no database file

#### Scenario: Migration runs under different configuration
- **WHEN** a service's migration command runs against the same database under two configurations that differ in anything but the database location and log level
- **THEN** both runs produce the same schema and the same rows

#### Scenario: The API-credit service starts on a fresh database
- **WHEN** the API-credit service starts against a database its migration command has just created
- **THEN** its startup seeds the `default` resource pool after the startup check passes, and its migrations wrote no pool

### Requirement: Shared Dynaconf bootstrap preserves consumer policy

Compute provisioning and e2e MUST use the shared `arkhai-kit-config` bootstrap for profile parsing, base-then-profile include resolution, and Dynaconf construction. The shared bootstrap MUST receive configuration-directory and active-profile values explicitly from each composition root and MUST preserve consumer-owned settings-file, dotenv, secret-file, environment-prefix, nested-key, merge, and missing-include policy rather than imposing one common policy on those consumers.

#### Scenario: Compute provisioning loads optional profiles

- **WHEN** compute provisioning supplies no `CONFIG_DIRECTORY` override and selects one or more `ACTIVE_PROFILES`
- **THEN** the shared bootstrap resolves the service-local config directory, orders `config.yml` before selected profile files, filters missing include files, and constructs Dynaconf with the provisioning settings file, `PROVISIONING` environment prefix, supported normal `.env` discovery, disabled Dynaconf environments, and merge enabled; it does not add `.env.local` loading

#### Scenario: E2E loads profile and secret layers

- **WHEN** e2e supplies a config-directory override and selects one or more active profiles
- **THEN** the shared bootstrap orders `config.yml` before every requested profile path without filtering missing includes and constructs Dynaconf with project `settings.toml` followed by `.secrets.toml`, the project `.env` path, the `ARKHAI` environment prefix, disabled Dynaconf environments, and merge enabled; dotenv-sourced `ARKHAI_*` values participate at environment precedence without overwriting already-set process values

### Requirement: Installable package boundaries
Published wheels MUST resolve internal runtime dependencies by distribution version or a supplied wheel directory and MUST NOT encode parent-directory monorepo paths in customer-facing lock metadata.

#### Scenario: Wheel is installed outside the monorepo
- **WHEN** its dependencies are available from PyPI or `--find-links`
- **THEN** installation succeeds without the repository's relative directory layout

### Requirement: Independently deployable bare-metal seller role
The bare-metal storefront MUST be buildable as a wheel from the repository `.dist` artifact set and as a dedicated image containing its declared domain and shared-role dependencies. It MUST own a writable database distinct from every other storefront, with separate immutable agreement-artifact, fulfillment-lifecycle, and reservation-to-site routing tables. It MUST read its configuration as every storefront does, from `storefront.toml`, `storefront.json`, and the Secret overlay `storefront.secrets.toml`, under the keys the other compute storefront uses for the same concepts. Operator configuration MUST bind every stable site identifier to one exact authority URL and to exactly one service peer, whose durable active principals that site's responses and callbacks are both verified against, while the signer credential remains in a Secret, read from the file `Identity.credential_file` names, and diagnostics carry no credential. A site's URL is public configuration, refused at startup if it carries credentials, so it may appear in a diagnostic's error text, although a report of the site bindings never names it.

#### Scenario: Bare-metal storefront package is installed
- **WHEN** the distribution is installed from staged wheels outside the source checkout
- **THEN** the `bare-metal-storefront` entry point and `market.storefront_contributions` hook load without editable sibling packages

#### Scenario: Operator enables only bare-metal
- **WHEN** the bare-metal storefront service is enabled and VM storefront is disabled
- **THEN** the service starts with its own persistence and trusted-site configuration without waiting for or referencing a VM storefront

#### Scenario: Operator enables both compute storefronts
- **WHEN** an operator runs both the VM and the bare-metal storefront services
- **THEN** they are separate processes with separate writable storefront databases and explicit public service URLs or gateway paths, each beside a provisioning service of its own, and the umbrella chart refuses to render a release that binds the bare-metal storefront to the provisioning service its VM storefront uses

#### Scenario: Site configuration is diagnosed
- **WHEN** health or operator status reports configured bare-metal site bindings
- **THEN** it reports stable site IDs and canonical authority principals but no authority URL, signer credential, provider configuration, or private inventory

#### Scenario: A site has no service peer
- **WHEN** the bare-metal storefront starts with a configured site that no service peer is bound to, or that two are
- **THEN** it refuses to start, naming the site

#### Scenario: Helm deploys the one-domain role
- **WHEN** an operator supplies the storefront's public configuration, an existing signer credential Secret, an optional existing Secret overlay, one persistent volume, and a pinned dedicated image to `helm/charts/bare-metal-storefront`
- **THEN** the chart renders the configuration into `storefront.json` with the mounted credential's path as `Identity.credential_file`, mounts it, the overlay and the credential's Secret key as read-only files, injects only the configuration directory through the environment, and renders one unprivileged storefront process with startup, liveness, and readiness probes and no wait or import dependency on the VM storefront

### Requirement: Installable compute provisioner

The extracted compute-provisioning distribution MUST install outside the repository layout with all declared runtime dependencies and MUST expose supported commands for its API and worker roles.

#### Scenario: Wheel is installed from built artifacts

- **WHEN** an operator installs the compute provisioner and selected adapter extras from built wheels without editable parent-directory sources
- **THEN** API and worker commands resolve their dependencies and start using the supplied configuration

### Requirement: Extracted service image

The repository MUST provide one destination compute-provisioning image whose startup, routes, background lifecycle, persistence, and shutdown behavior match the migrated service.

#### Scenario: Destination image starts

- **WHEN** the image starts with VM and bare-metal adapters and an existing compatible database
- **THEN** migrations initialize once, readiness becomes healthy, configured background tasks run, and graceful shutdown cancels them without corrupting job or lease state

### Requirement: Coordinated deployment cutover

Deployment manifests and operator configuration MUST reference the destination package, commands, and image, and MUST NOT retain the old VM-owned generic service after cutover.

#### Scenario: Repository deployment references are checked

- **WHEN** package, image, command, and manifest references are scanned after migration
- **THEN** all active deployments use the compute-owned service and no runtime path depends on the repository's parent-directory layout

### Requirement: Payment credentials stay with their owning process

The Arkhai payments API key MUST reach only its owning buyer or seller process. Outside loopback the payments service origin MUST use HTTPS. Public renderings MUST omit resolved credentials and contain no payment authority, provider, database or worker deployment. The payments and mediation lane doubles are development fixtures, not payment or dispute authorities: only the end-to-end lanes and the local release, whose own values enable their subcharts, run them, and release values never enable them.

#### Scenario: A non-loopback origin is plain HTTP

- **WHEN** a buyer or seller process's `[Settlement.arkhai_payments]` names an `http://` service origin on a non-loopback host
- **THEN** its configuration is refused, naming the HTTPS requirement

#### Scenario: A release is rendered from release values

- **WHEN** the umbrella chart is rendered without the local release's values
- **THEN** it renders no payments double, no mediation double and no other payment or dispute authority

### Requirement: Marketplace deployment config contains consumer data only

Arkhai payment consumers MUST use `[Settlement.arkhai_payments]` for trusted service origin, Ed25519 receipt identity, fee policy, and the owner's API key — a storefront's as `api_key` in its secret overlay, a buyer's as the environment-variable name `api_key_env` its provider reads — and `[[Dispute]]` and `[[DisputeCredential]]` entries for the dispute authorities they offer or accept; registry descriptors may recommend authorities.

#### Scenario: Payments consumer is rendered

- **WHEN** an operator enables Arkhai payments
- **THEN** only consumer policy and credential references enter marketplace public configuration, a storefront's key reaching it in its secret overlay, while the independently operated payments service owns its ledger and provider roles

### Requirement: Packaging preserves provider separation

Marketplace builds MUST install `arkhai-kit-arkhai-payments` from the staged wheelhouse and consume its generated public JSON Schema models. Marketplace packages MUST NOT import payment-service implementation source or include Stripe SDKs or provider credentials. Internal dependency updates MUST rebuild `.dist` and explicitly reinstall changed wheels at reinit.

#### Scenario: Payments kit changes

- **WHEN** a consumer is reinitialized after a payments-kit update
- **THEN** it installs the rebuilt wheel rather than an editable sibling source or stale installed distribution

### Requirement: Identity configuration separates public and secret material

Private identity credentials MUST arrive through service-scoped Secret references and MUST NOT enter committed values, ConfigMaps, manifests, run logs, public principal fields, public URLs, or generated evidence. Payment consumer profiles MUST keep provider credentials and bank/card data out of marketplace roles. Owner-scoped API credentials are separate from marketplace signing credentials. Runtime MUST derive the public principal from the credential and compare it with configured public identity before readiness.

#### Scenario: Public identity configuration contains a private credential

- **WHEN** a values file, ConfigMap, release artifact, readiness response, log, or conformance fixture contains private identity material
- **THEN** validation fails and the value is not deployed or published

#### Scenario: Payment credential enters public values

- **WHEN** a public ConfigMap contains the resolved payments API key
- **THEN** validation fails before deployment

#### Scenario: Payments-only storefront is rendered

- **WHEN** a profile enables only Ed25519 marketplace identity and Arkhai payment settlement
- **THEN** Helm/Compose rendering requires the identity Secret reference but no wallet, chain, RPC, deployed-address, or gas configuration

#### Scenario: Identity secret is missing

- **WHEN** a role has a public principal but cannot load matching private credential material
- **THEN** startup fails before serving authenticated routes, publishing, negotiating, or submitting settlement operations

#### Scenario: A service-peer profile is rendered

- **WHEN** a storefront and provisioning authority are configured to trust one another
- **THEN** ordinary configuration contains each exact scheme-tagged public principal and site trust binding, while each service's matching signer credential is supplied only through its own Secret boundary

### Requirement: Deployment uses one settlement hierarchy

Storefront and buyer TOML, committed defaults, environment overlays, Helm values/schema/templates, Compose, examples, and generated configuration MUST use the same typed `[Settlement]` root and mechanism subsection names. Marketplace deployment MUST keep public identity, wallet/chains, and mechanism trust/policy separate from Secret-injected credentials, and MUST reject payment-provider/admin/webhook secrets or payment-service-owned state.

#### Scenario: Payment-only role starts

- **WHEN** marketplace identity, trusted Arkhai payments consumer policy, and owner-scoped credentials are supplied with Alkahest disabled
- **THEN** the role does not construct a wallet, chain, or RPC client

#### Scenario: Legacy environment variable remains

- **WHEN** startup receives a removed settlement configuration path after cutover
- **THEN** readiness fails with the corresponding new path and migration command rather than applying hidden precedence

### Requirement: Configuration cutover is atomic and coordinated

Migration tooling MUST be deployable before runtime rejection, and production cutover MUST preview, back up, migrate, and validate every storefront and buyer configuration file, Secret mapping, Helm value, Compose environment, and automation caller before enabling the clean-cutover release. Old and new names MUST NOT be accepted concurrently by runtime. Rollback before activation MUST restore the matching config and prior artifacts together.

#### Scenario: Helm values and image contract differ

- **WHEN** a new image receives old settlement values or an old image receives new settlement values
- **THEN** schema validation or startup readiness fails before publication or settlement mutation

### Requirement: A storefront chart passes service configuration through

A storefront chart MUST render an agent's service configuration from its values
without enumerating the service's keys, so a setting or settlement mechanism the
storefront gains deploys through values alone with no template or hand-written schema
change. The chart MUST NOT supply a default for a service setting and MUST NOT
implement a service's semantic validation of its own configuration.

The chart MAY add a value only the release knows: the agent's port, which MUST equal
the port its container, probes, and Service use; the agent's Service URL as its public
URL; the internal registry's and provisioning service's URLs; a `default` capacity
site bound to the effective provisioning URL; and the database path under the
persistence mount. Except for the port, it MUST add each only where the agent's
configuration does not state it.

A value whose position depends on a name only the release creates — trust for the
internal registry, keyed by that registry's derived URL — MUST be stated by the
operator as a chart-level agent value and written by the chart under the derived key.
Trust MUST be stated by the operator and checked by the chart; the chart MUST NOT add
a principal to a trust list.

The chart MAY refuse a release whose parts disagree with each other: internal-registry
trust whose authority or principals do not include the release's registry identity;
provisioning trust, or a provisioning service peer for a site bound to the internal
provisioning service, that does not include the release's provisioning principal; or a
stated port that differs from the agent's. The chart MUST match every key it reads or
writes as the storefront's loader matches it, without regard to case, and MUST refuse a
configuration that states one key in two spellings at any depth.

A chart that runs several agents MUST key them by agent name, never list them. A
`null` assigned to a mapping key in a values file MUST remove that key — whether it
names an agent, a value of an agent, or a key at any depth of an agent's
configuration, including mapping keys inside list elements — whether or not the
Helm release's merge removed it. A removed key MUST reach no agent-reading template,
and the agent MUST render as it would had the key never been stated. The chart MUST
NOT render `null` as a mapping value. List elements MUST retain their item schema's
meaning; a `null` list element MUST NOT be removed by mapping-key normalization.

An agent map that names no agent once its null-valued entries are removed MUST be
refused at render, as an empty agent map is refused by the values schema, and so
MUST an agent that states no port or no identity once its null-valued keys are
removed, naming the agent and the missing value. A key the values schema refuses
MUST stay refused when its value is `null`.

A values file using a retired values shape MUST be refused at render, naming the
retired key, rather than passed through as keys the storefront ignores.

#### Scenario: A storefront gains a settlement mechanism

- **WHEN** an operator adds a mechanism's section and its priority entry to an agent's
  configuration values
- **THEN** the rendered storefront configuration carries the section exactly as
  written
- **AND** no chart template or hand-written values schema changed

#### Scenario: Numbers and strings keep their type

- **WHEN** an agent's configuration carries integers, including ones above a million,
  fractional numbers, and an EVM address
- **THEN** the storefront reads each integer as an integer, each fractional number as
  a number, and the address as a string

#### Scenario: An operator omits a mechanism setting

- **WHEN** an agent's configuration omits a setting the storefront defaults
- **THEN** the rendered configuration omits it and the storefront applies its own
  default

#### Scenario: A setting fails the storefront's semantic validation

- **WHEN** an agent's configuration passes the values schema but carries a value the
  storefront's typed configuration refuses
- **THEN** the chart renders it unchanged and the storefront refuses it at startup

#### Scenario: The release knows a value the agent omits

- **WHEN** an agent's configuration names no registry, no provisioning URL, no
  capacity sites, and no database path
- **THEN** the rendered configuration carries the internal registry's URL with the
  agent's internal-registry trust under it, the provisioning service's URL, a
  `default` site bound to that URL, and a database path under the persistence mount
- **AND** a value the agent states is rendered as stated

#### Scenario: Release parts disagree

- **WHEN** an agent's internal-registry trust or provisioning trust omits the
  release's principal, or its stated port differs from the agent's port
- **THEN** rendering fails with a message naming the disagreement

#### Scenario: A key is stated in two spellings

- **WHEN** an agent's configuration states both `Settlement` and `settlement`, or
  one nested key in two spellings
- **THEN** rendering fails naming both

#### Scenario: A release-owned key is spelled differently

- **WHEN** an agent's configuration states `Port` with a value other than the agent's
  port
- **THEN** rendering fails naming the disagreement

#### Scenario: A values file uses the retired shape

- **WHEN** an agent's values use a retired key such as `seller` or `storefrontDomains`
- **THEN** rendering fails naming the key

#### Scenario: An overlay removes an agent

- **WHEN** a values file sets to `null` an agent an earlier values file defines
- **THEN** no workload, Service, ConfigMap, Secret, or volume is rendered for that agent
- **AND** the release's other agents render as they would without it

#### Scenario: An overlay removes the only agent

- **WHEN** a values file sets to `null` the only agent an earlier values file defines,
  through the umbrella chart or the storefront chart alone
- **THEN** rendering fails naming the empty agent map

#### Scenario: An overlay removes a defaulted setting

- **WHEN** a values file sets to `null`, at any depth, a key of an agent's
  configuration that the storefront defaults and the chart does not add
- **THEN** the rendered configuration omits the key and the storefront applies its own
  default

#### Scenario: An overlay removes a value the release knows

- **WHEN** a values file sets to `null` a key of an agent's configuration that the
  chart adds when it is absent, such as `db_path`, `registry.urls`, or `port`
- **THEN** the rendered configuration carries the release's value, as when the agent's
  configuration omits the key

#### Scenario: An overlay removes a required setting

- **WHEN** a values file sets to `null` a setting the storefront requires and the chart
  does not add
- **THEN** the chart renders the configuration without it and the storefront refuses
  it at startup

#### Scenario: An overlay removes a chart-level agent value

- **WHEN** a values file sets to `null` an agent's `component`, `configMapName`,
  runtime `secret`, or Alkahest address book, or a key under either of the last two
- **THEN** the agent renders as it would had the value never been stated: its name as
  the component, the generated ConfigMap name, no runtime overlay or address book, and
  for a key under them its default, or none mounted where the key names the Secret or
  ConfigMap to mount

#### Scenario: An overlay removes an agent's port or identity

- **WHEN** a values file sets an agent's `port` or `identity` to `null`
- **THEN** rendering fails naming the agent and the missing value

#### Scenario: An overlay removes internal-registry trust

- **WHEN** a values file sets an agent's `internalRegistryTrust` to `null` while the
  agent uses the internal registry
- **THEN** rendering fails naming the missing internal-registry trust, not the `null`

#### Scenario: A refused key stays refused as null

- **WHEN** a values file sets a key the values schema refuses, such as a wallet's
  private key, to `null` in an agent's configuration
- **THEN** rendering fails naming the key

### Requirement: A storefront reads chart-rendered configuration between its file and its overlay

A storefront MUST read its public configuration from `storefront.toml`, then
`storefront.json`, then its Secret overlay `storefront.secrets.toml`, under its
configuration directory, with a later file winning on a conflicting key. The rendered
layer is JSON so that every string, including a 160-bit EVM address, is read back as a
string. Its
configuration-reporting commands MUST report the configuration the server loads,
merged by the same rules, including when only the rendered files are present, and
MUST NOT print the Secret overlay verbatim.

#### Scenario: A chart-deployed storefront starts

- **WHEN** the configuration directory holds a rendered `storefront.json` and a
  `storefront.secrets.toml`, and no `storefront.toml`
- **THEN** the storefront loads both, with the overlay's values winning
- **AND** `market-storefront config show` reports the merged configuration

#### Scenario: Two layers spell a section differently

- **WHEN** one layer states `[Chains.anvil]` and a later layer states `[chains.anvil]`
- **THEN** `market-storefront config show` reports one merged `chains` section, as the
  server loads it

#### Scenario: The raw layers are shown

- **WHEN** an operator runs `market-storefront config show --raw`
- **THEN** each public layer present is printed verbatim under its path, in load
  order, and the Secret overlay is not printed

### Requirement: Buyer profile deployments separate XDG state and provider secrets

Buyer public configuration, mutable profile metadata, run logs, and credential material MUST occupy separate deployment mounts. `XDG_CONFIG_HOME`, `XDG_DATA_HOME`, and `XDG_STATE_HOME` MUST be explicit for one-shot and long-running buyer roles. Profile-store directories/files MUST deny group/other writes; strict credential files MUST be regular non-symlink files owned by the buyer process with no group/other permission bits.

Compose and Helm buyer jobs MUST persist the profile metadata directory across restart and mount the exact provider secret only into the buyer process. Generated TOML, ConfigMaps, arguments, evidence, and release artifacts MUST omit secret values and removed buyer `[Identity]` fields.

#### Scenario: A headless buyer pod restarts

- **WHEN** the pod is recreated with the same profile PVC and strict credential Secret
- **THEN** it selects the same stable profile and resumes version-3 runs without reconstructing identity from a wallet or public config

### Requirement: Legacy buyer identity migration activates atomically

An operator MUST preview and explicitly import legacy buyer identity into one exact profile before removed fields are deleted. Profile-store and all run-log candidates MUST validate before activation; an incomplete durable migration manifest blocks buyer work and supports complete restoration before profile-based effects occur.

#### Scenario: Migration is interrupted

- **WHEN** replacement fails after one candidate was written
- **THEN** startup refuses mixed state and recovery restores every recorded original before retry

### Requirement: Multi-domain storefront configuration is explicit

A compute-family storefront deployment MUST configure a non-empty public list of domain registrations, each naming one contribution, offering mode, exact domain identity, and supported contract version. The image MUST contain the shared shell and every enabled contribution as staged immutable wheels. Helm and Compose MUST run one process against one single-writer SQLite volume, render trusted sites independently, and keep signer credentials, provider settings, SSH material, and private results in Secret-only channels.

Packaged storefront settings MUST NOT select a default registration. The
operator-supplied list is the complete selection after configuration layering,
not an extension of an image-owned domain choice.

#### Scenario: Combined storefront is rendered

- **WHEN** VM and bare-metal registrations are configured with complete trusted sites
- **THEN** the rendered workload starts one common storefront command and database with both public registrations and no private credential in ConfigMaps, arguments, or image layers

#### Scenario: Registration package is absent

- **WHEN** preflight cannot find a configured contribution or its complete exact contract
- **THEN** activation remains quiesced and reports the missing contribution/mode/domain/version without serving new work

#### Scenario: Operator config selects several domains

- **WHEN** an operator overlay selects VM and bare-metal registrations
- **THEN** the effective configuration contains exactly those two registrations, with no packaged registration appended by configuration merging

### Requirement: Deployable stack per market domain

Every market domain intended for deployment MUST have a stack definition that
stands its services up through the repository's ordinary images and public
process contracts. Domain stack definitions MUST follow the same topology
conventions, select an exact domain contribution and version, persist each
authority's state independently, and carry credentials only through explicit
service-scoped Secret references. A domain without such a stack MUST NOT be
described as deployable.

#### Scenario: A domain is stood up

- **WHEN** an operator stands up a market domain's services
- **THEN** its stack definition composes the exact registry, storefront, domain authorities, and optional buyer role without source sharing, provider shortcuts, or committed secret values

#### Scenario: A domain's deployment topology changes

- **WHEN** a domain contribution moves between a standalone storefront and a shared multi-domain storefront process
- **THEN** only the stack's contribution/config binding changes while public domain identity, selected-site routing, and scenario endpoints remain exact

### Requirement: Payment, dispute and site authority state keep their owners

The payments service owns transaction, ledger, hold-release, hold-extension and fee state, and the agreement's dispute authority owns case and outcome state. VM and bare metal MUST keep selected-site authority bindings independent of payment trust. API credits MUST keep its registry, credits authority, gated application, storefront and buyer roles separate.

#### Scenario: A payments deal is accepted on a bare-metal site

- **WHEN** a bare-metal storefront accepts an Arkhai payments deal on a selected site
- **THEN** the deal's site binding rests on that site's own authority trust, not on the payments receipt identity, and the storefront keeps no ledger of the payment

### Requirement: Domain payment persistence is role-owned

Storefront databases MUST persist exact Agreement bytes and opaque settlement data in `negotiation_threads`; domain receipt and fulfillment or grant progress MUST stay under that storefront's ordered migrations.

#### Scenario: Seller restarts after payment approval

- **WHEN** the storefront reloads an accepted payment negotiation
- **THEN** it retrieves the same mandate and transaction ID from its negotiation state and resumes domain progress without migrating a Stripe profile, credential, or operation ID

### Requirement: Externally produced dependencies resolve from a declared index

A distribution this repository depends on but does not build MUST be declared as
an ordinary dependency and resolved from a declared package index. It MUST NOT
be obtained by copying a prebuilt artifact into the build output directory, and
no build target may special-case its acquisition.

The build output directory MUST contain only artifacts this repository builds.
An externally produced distribution arriving there is indistinguishable from a
locally built one, which is what allows a build to report success while
producing nothing.

Resolution MUST succeed from a clean checkout with no credential and no access
to the repository that produced the distribution, including from a fork.

#### Scenario: A consuming project is built

- **WHEN** any project depending on an externally produced distribution is
  initialized or tested
- **THEN** the distribution resolves from the declared index, and no target
  stages, copies, or verifies a release to make that possible

#### Scenario: The wheelhouse is built

- **WHEN** the repository builds its distributions
- **THEN** the build output directory contains every distribution built here and
  no distribution produced elsewhere

#### Scenario: A fork builds the repository

- **WHEN** a pull request from a fork builds and tests the repository
- **THEN** it succeeds, because every dependency is publicly resolvable and none
  requires a credential a fork is not given

### Requirement: Deployment documentation states how a dependency is obtained

Deployment and release documentation MUST state, for every distribution this
repository depends on and does not build, which index serves it and how a
developer or a build obtains it.

An undocumented acquisition path survives as folklore and is reconstructed
incorrectly by the next reader, which is how a staging step with no documented
owner came to be a prerequisite of running unit tests.

#### Scenario: A contributor obtains an external dependency

- **WHEN** a contributor needs to know where an externally produced distribution
  comes from
- **THEN** deployment documentation names the index and the resolution path
  without requiring them to read the build system to infer it

### Requirement: Internal distributions are consumed as wheels from the repository wheelhouse

Internal Python distributions MUST be built into the repository wheelhouse (`.dist`)
and consumed from it. A project MUST NOT resolve another repository distribution
through a relative or editable source path, and MUST NOT declare the wheelhouse's
location itself; the tool that syncs or locks the project supplies it. A Docker stage
that resolves internal packages MUST copy the wheelhouse from the build context, so a
wheel change invalidates that stage.

#### Scenario: A consumer resolves a sibling distribution

- **WHEN** a project that depends on another repository distribution is locked
- **THEN** its lock records that distribution from the repository wheelhouse, not from
  a source path or a package index

#### Scenario: A repository distribution resolves from an index

- **WHEN** any lock resolves a distribution that a repository project declares from a
  package index, or from a local registry other than the repository wheelhouse
- **THEN** the packaging check fails and names the lock and the distribution

#### Scenario: A project declares a sibling source

- **WHEN** a project's `pyproject.toml` names a repository distribution through a
  relative source path, or declares a `find-links` location
- **THEN** the packaging check fails and names the project

### Requirement: Each distribution is one flat import package under src

Each repository Python distribution MUST build its wheel from exactly one top-level
import package located at `src/<package>` in its project, and its project environment
MUST install it editable. A project MUST NOT map a directory onto a different import
path, disable editable installation, or declare rebuild cache keys to compensate for
either.

#### Scenario: A module is edited

- **WHEN** a developer edits a module of the project under test
- **THEN** the next test run imports the edited module without a sync

#### Scenario: A project maps its directory onto a nested import path

- **WHEN** a wheel target includes files from outside `src/<package>` or places them
  under another import path
- **THEN** the packaging check fails and names the project

### Requirement: A project environment refreshes exactly the internal packages its lock installs

A rebuilt wheel keeps its version, so a sync keeps both an environment's installed copy
and the lock's recorded dependencies for it unless told otherwise. A project's `reinit`
MUST upgrade and reinstall every package its `uv.lock` resolves from the repository
wheelhouse, and MUST derive that set from the lock when it runs rather than list it.
Upgrading re-reads a same-version wheel's metadata and MAY rewrite the lock's recorded
dependencies; reinstalling replaces its installed code. Packages resolved from an index
or from source are not refreshed. If the set cannot be derived, the sync MUST NOT run.

Every project with tests whose lock resolves a package from the repository wheelhouse MUST
have a `reinit` target, and that target MUST delegate to the shared derivation without
naming packages.

#### Scenario: A rebuilt wheel gains a dependency without a version change

- **GIVEN** an internal wheel rebuilt at the same version with new code and a new
  dependency
- **WHEN** a consumer's `reinit` runs
- **THEN** the consumer environment has the new code and the new dependency, and its
  lock records the dependency

#### Scenario: A new internal dependency is refreshed without editing any list

- **WHEN** a project's lock gains a package resolved from `.dist` and its `reinit` runs
- **THEN** that package is upgraded and reinstalled with no edit to the project's
  Makefile

#### Scenario: The lock cannot be read

- **WHEN** `reinit` runs and the project's lock is missing or unparseable
- **THEN** it fails before syncing rather than syncing with no package refreshed

#### Scenario: A hand-written list is refused

- **WHEN** a `reinit` recipe, or a recipe it depends on in the same Makefile, names a
  package in an upgrade, reinstall, or refresh flag, or syncs without the shared
  derivation
- **THEN** the packaging check fails and names the project

### Requirement: An image installs the committed lock

An image that installs a project's dependencies MUST install them from that project's
committed lock, used unmodified, and MUST NOT relock: the build MUST fail rather than
resolve when the lock does not match the project. It MUST derive the internal packages
the same way the project's `reinit` does and MUST reinstall each, so a persistent
package cache cannot supply a previous build of a same-version wheel. An image that
installs the project's own distribution MUST install it from the wheelhouse alone, at
the version the project declares, without a version literal in the image definition;
every other repository distribution it contains MUST come from the lock. An image
definition MUST NOT list internal packages or rewrite a lock.

#### Scenario: A wheel is rebuilt without a version change

- **GIVEN** a wheel in `.dist` rebuilt with new code at the same version, and an image
  builder whose persistent cache holds the previous build
- **WHEN** the image is built
- **THEN** it contains the new code

#### Scenario: The committed lock does not match its project

- **WHEN** an image is built from a lock that no longer satisfies the project's
  `pyproject.toml`
- **THEN** the build fails rather than relocking

#### Scenario: The project's own wheel is missing from the wheelhouse

- **WHEN** an image installs its own distribution and `.dist` holds no wheel of the
  declared version
- **THEN** the build fails rather than installing from a package index

#### Scenario: A project's version is bumped

- **WHEN** a project's declared version changes and its image is rebuilt
- **THEN** the image installs that version with no edit to the image definition

#### Scenario: An image definition names packages

- **WHEN** a Dockerfile that copies `.dist` names a package in a refresh, upgrade, or
  reinstall flag, spells a repository distribution's version, rewrites a lock, or
  installs from the wheelhouse other than through the shared derivation
- **THEN** the packaging check fails and names the Dockerfile

### Requirement: Locks are refreshed without installing

The repository MUST provide one command that relocks projects against the current
wheelhouse, upgrading every internal package each lock resolves from it, without
creating or modifying any environment. Because `uv lock --check` alone cannot observe a
same-version wheel's changed dependencies, the command MUST relock every project it is
given rather than skipping those a check reports current.

#### Scenario: A dependency is added to a torch-bearing project

- **WHEN** a developer edits the project's dependencies and runs the lock command
- **THEN** its lock is rewritten from package metadata and no dependency is downloaded
  or installed

#### Scenario: Locks are current

- **WHEN** the lock command runs and nothing has changed
- **THEN** no lock changes

### Requirement: One Python version is declared for the repository

The repository MUST declare one Python version for project environments and images in
a single root declaration. Project environments MUST be created with it, and image
definitions MUST default to it. No other declaration of a Python version for syncing or
building MAY disagree with it.

#### Scenario: A project environment is created on a host with a newer Python

- **WHEN** `reinit` runs on a host whose default Python is newer than the declared one
- **THEN** the environment uses the declared version

#### Scenario: A target creates the environment without reinit

- **WHEN** a project's test or service target runs uv and no project environment exists
- **THEN** the environment it creates uses the declared version

#### Scenario: A CI job checks out conditionally

- **WHEN** a CI job's checkout runs only under a condition
- **THEN** the step that reads the Python declaration runs under the same condition, and
  the packaging check fails if it does not

#### Scenario: An image default disagrees

- **WHEN** a Dockerfile's Python version default, a Makefile's `--python` value, or a
  project-level version file differs from the root declaration
- **THEN** the packaging check fails and names the file

### Requirement: Packaging conventions are checked mechanically

One repository target MUST build the repository wheelhouse and then run every
packaging check — environment setup, lock currency, Python version, project layout, and
package architecture — failing if any fails. Each check MUST also be runnable alone. The
checks MUST read only the committed tree and the built wheelhouse, and MUST NOT resolve
dependencies, relock, or contact a package index; building the wheelhouse retains
whatever its isolated builds need.

Lock currency MUST fail on a lock that no longer satisfies its project; on a lock that
pins an internal package at a version the tree does not build; and on a lock whose
record of an internal package disagrees with that package's wheel in the wheelhouse —
a requirement added or removed, unconditionally or under an extra in use, or
a locked dependency version the wheel's requirement no longer admits.

#### Scenario: A lock pins a superseded internal version

- **WHEN** an internal distribution's declared version is bumped and a consumer's lock
  still pins the previous one
- **THEN** the packaging check fails and names the consumer and the package

#### Scenario: An empty extra a consumer requests gains a requirement

- **GIVEN** a consumer that requests an extra of an internal wheel while that extra has no
  requirements, and the wheel rebuilt at the same version with a requirement under it
- **WHEN** the packaging check runs
- **THEN** it fails and names the consumer, the package and extra, and the requirement

#### Scenario: A same-version wheel gains a requirement

- **GIVEN** an internal wheel rebuilt at the same version with a new requirement, and a
  consumer lock not refreshed since
- **WHEN** the packaging check runs
- **THEN** it fails and names the consumer, the package, and the requirement

#### Scenario: A package breaks an architecture rule

- **WHEN** a project's source imports an internal distribution its `pyproject.toml` does
  not declare, or depends on a package its layer or scope does not permit, and no
  exception row excuses it
- **THEN** the packaging check fails and names the project, the file and line, and the
  rule

#### Scenario: Every convention holds

- **GIVEN** a tree that follows every convention and a built wheelhouse
- **WHEN** the packaging checks run with no network access
- **THEN** they succeed

#### Scenario: An index the locks resolve from is unreachable

- **WHEN** the packaging target runs where the PyTorch index cannot be reached
- **THEN** its result is the same as where it can

### Requirement: Aggregate kit tests cover every kit

The aggregate kit test target MUST build prerequisite kit wheels and invoke every kit
subproject's default test suite. Standalone targets MAY remain for focused development,
but the aggregate MUST NOT silently omit a kit.

#### Scenario: A kit is added

- **WHEN** a kit subproject with a default test suite exists
- **THEN** the aggregate kit test target runs that suite

### Requirement: A storefront's configuration reaches it through its configuration system

Every configuration value of a storefront MUST be supplied through its configuration system:
its configuration files, its secret overlay, and its loader's documented override layer. A
secret MUST reach it as a setting in its secret overlay, never as an environment variable its
configuration names; its signing credential, which is never a setting, MUST reach it as a file
whose path its configuration names. A value MAY be supplied outside that system only when it
controls which configuration is loaded — the configuration directory and the profiles to
layer. A storefront's chart MUST know a configuration value only where the deployment itself
needs it for a stated reason, such as the port its container, probes, and Service share, or
the CA bundle and credential file paths it mounts, and MUST supply outside the configuration
system only values of that kind. Conformance is a compliance check of the source and charts,
not a runtime refusal: a storefront MUST NOT refuse to start because a setting reached it
through its environment, and the loader's override layer remains available to an operator.
The check and tests of "A service's environment reads are checked in its source and
definitions" hold a storefront's source, Compose stacks and images to this requirement.

#### Scenario: An operator overrides a setting on a development cluster

- **WHEN** an operator injects a setting through the loader's environment override layer into a
  running deployment and restarts it
- **THEN** the storefront starts and applies the override

#### Scenario: The chart renders a storefront's environment

- **WHEN** the bare-metal chart is rendered, with or without its CA bundle option
- **THEN** its pod environment carries only the configuration directory, and every other
  value, the signing credential, the payments key and CA bundle path included, is in a
  mounted configuration, credential, or secret overlay file

#### Scenario: A storefront's source reads a setting from its environment

- **WHEN** a storefront's source reads a setting directly from its environment, outside its loader
- **THEN** the environment-read check fails, naming the file and the line

### Requirement: The provisioning chart mounts operator files it gives no meaning
The provisioning chart MUST render each entry of `configFiles` verbatim into its ConfigMap and mount it read-only in the application container at `/app/config/<name>`, beside the rendered profile. The chart MUST NOT derive a setting from an operator file: a setting under `config` names it by that path. The values schema MUST refuse a name that is not a single file name, a name the chart mounts itself, and `config.yml` or `config-*.yml` and their `.yaml` forms, which the service would load as configuration profiles. A file's content and name MUST reach the container exactly as given.

#### Scenario: An operator supplies a fresh site's seed
- **WHEN** a release sets `configFiles` with a `pool-seed.yaml` entry and `config.pool_seed_path` to `/app/config/pool-seed.yaml`
- **THEN** the file renders and mounts at that path, and the rendered profile carries the setting as stated

#### Scenario: An operator file takes a reserved name
- **WHEN** a release names an operator file `pool-definitions.yaml`, `config.yml`, `config-production.yml`, `..`, or a path rather than a file name
- **THEN** rendering fails naming the refused name

### Requirement: A deployment does not wait on a service's dependencies

A chart MUST NOT hold a service back with init containers that wait for or validate its
external dependencies, such as a registry, a chain, or a site, and a service MUST NOT
wait for one, or refuse to start because one is unreachable, in its own startup. The only
init container a chart runs for a service is that service's own migration, which acts on
its own state. The service MUST start while a dependency is unreachable, report the
dependency as degraded in its status while its process health check answers, and recover
without a restart when the dependency answers. A chart whose service starts slowly MUST
give it a startup probe, so that a slow start is not judged by its liveness probe.

#### Scenario: The VM storefront starts before its registry and chain

- **WHEN** the VM storefront starts while its registry, its site, and its chain are
  unreachable
- **THEN** it starts and answers its health check; its status reports the registry check
  unreachable, the storefront degraded, and Alkahest unready with a reachability blocker;
  its publication cycle holds the listings of the site whose projection it has not loaded
  and closes none of them
- **AND** Alkahest becomes ready once the chain answers, and publication reaches the
  registry once it answers, both without a restart

#### Scenario: A storefront starts before its site or service

- **WHEN** the VM storefront starts while its provisioning service is unreachable, or the
  API-credit storefront while its credits service is
- **THEN** it starts and answers its health check, calls to that service fail retryably,
  and they succeed once it answers, without a restart

#### Scenario: A storefront chart renders

- **WHEN** the VM or bare-metal storefront chart is rendered
- **THEN** its Deployment carries exactly one init container, the storefront's migration
  command from the application's image, none that waits on a dependency, and its
  container carries a startup probe

#### Scenario: The registry chart renders

- **WHEN** the registry chart is rendered
- **THEN** its Deployment carries exactly one init container, the registry's migration
  command from the application's image over the registry's data volume

### Requirement: Helm test pods carry no workload selector labels

A Helm test pod MUST NOT carry every selector label of any workload its release deploys,
so that selecting a workload's pods by label never returns a test pod. A test pod MUST
carry the release's instance label and `app.kubernetes.io/component: test`, and MUST NOT
carry `app.kubernetes.io/name`.

#### Scenario: A registry's pods are selected

- **WHEN** an operator selects the registry Deployment's pods by its selector labels after
  `helm test` has run
- **THEN** only the registry's own pods are returned

#### Scenario: Both topology releases are rendered

- **WHEN** both local topology releases are rendered
- **THEN** no Pod annotated `helm.sh/hook: test` carries all of any rendered Deployment's
  `matchLabels` or any rendered Service's selector

### Requirement: Evolution preserves retained accepted representations

A change evolving retained signed or content-addressed state MUST preserve the
original accepted representation and identity. Proof verification MUST use the
owning protocol's canonicalization and framing over that representation before
conversion to an application view. A migration MUST NOT replace accepted content
with a current-model dump. Derived unsigned state MAY migrate separately.

#### Scenario: A decoded view gains a defaulted field

- **WHEN** an upgrade adds a defaulted field to the application view of retained
  bare-metal lease-ready evidence
- **THEN** original evidence bytes, digest, signature input, and supported v1
  decoding remain unchanged

#### Scenario: A derived field is renamed

- **WHEN** a migration renames derived state beside retained accepted content
- **THEN** the original accepted representation and identity are not rewritten

### Requirement: Preservation respects explicit support and retention boundaries

Representation preservation MUST NOT extend authorized retention, reverse deletion
or tombstoning, or reenable explicitly unsupported wire versions. A reader-removal
change MUST identify supported reference and read obligations and establish that
none still needs the reader. Zero nonterminal records alone MUST NOT establish
that retained terminal evidence or supported recovery is unused.

#### Scenario: Contact retention deletes an accepted payload

- **WHEN** the contact capability deletes payloads under its authorized policy
- **THEN** existing tombstone and refusal behavior remain authoritative, and the
  deleted payload is not presented as replacement content under its old proof

#### Scenario: A previous-wire payment mandate is loaded

- **WHEN** settlement data carries a mandate the settlement contract explicitly refuses
- **THEN** it remains refused and unchanged rather than converted or reenabled

#### Scenario: Terminal evidence still has supported readers

- **WHEN** no nonterminal contract needs a decoder but retained terminal evidence
  still has a supported read obligation
- **THEN** a removal change cannot declare that decoder unused from the
  nonterminal count alone

### Requirement: The provisioning chart renders a host definitions document

The provisioning chart MUST render a non-empty `definitions.hosts` value verbatim into its ConfigMap, mount it read-only at `/app/config/host-definitions.yaml`, and set `host_definitions_path` to that path in the rendered profile; an empty value MUST render no document, mount, or path. The values schema MUST refuse `host_definitions_path`, `inventory_path`, and `inventory_ini` under `config`, and `host-definitions.yaml` as a `configFiles` name. It MUST refuse `relay_definitions_path` under `config` as it refuses the pool and capacity paths, since the chart derives every definition document's path from its `definitions` value. The chart's values MUST NOT state `inventory_path`. A change to the document MUST change the ConfigMap checksum the deployment carries, so a release that edits it rolls the pod.

#### Scenario: A release supplies host definitions

- **WHEN** a release sets `definitions.hosts` to a host definitions document
- **THEN** the document renders into the ConfigMap, mounts at `/app/config/host-definitions.yaml`, and the rendered profile sets `host_definitions_path` to that path

#### Scenario: A release supplies no host definitions

- **WHEN** `definitions.hosts` is empty
- **THEN** no host document renders or mounts, and the rendered profile sets no `host_definitions_path`

#### Scenario: A release states the path or a retired inventory setting

- **WHEN** a release sets `config.host_definitions_path`, `config.inventory_path`, or `config.inventory_ini`
- **THEN** rendering fails naming the refused key

#### Scenario: A release states the relay definitions path

- **WHEN** a release sets `config.relay_definitions_path`
- **THEN** rendering fails naming the refused key

#### Scenario: A release edits its host definitions

- **WHEN** a release changes `definitions.hosts`
- **THEN** the deployment's ConfigMap checksum changes, and the pod is replaced

### Requirement: A storefront chart trusts a deployment-supplied CA bundle

The storefront and bare-metal storefront charts MUST offer an option that mounts a CA bundle from a deployment-supplied ConfigMap key, or alternatively a Secret key, into the storefront container and derives the agent configuration's `[Settlement.arkhai_payments].ca_bundle_path` from the option's presence, naming the mounted file. The chart MUST refuse a configuration that states a different `ca_bundle_path` while the option is set, MUST refuse the option, naming the section, when the configuration has no `[Settlement.arkhai_payments]` section or an empty one, MUST name no CA itself and supply no default, MUST NOT set `SSL_CERT_FILE`, and MUST render neither the mount nor the setting when the option is unset.

#### Scenario: The option names a ConfigMap key

- **WHEN** a release sets the CA bundle option naming a ConfigMap and key
- **THEN** the storefront container mounts that key, the rendered configuration's `ca_bundle_path` names the mounted file, and no `SSL_CERT_FILE` is set

#### Scenario: The option names a Secret key

- **WHEN** a release sets the CA bundle option naming a Secret and key instead
- **THEN** the storefront container mounts that key and the rendered configuration's `ca_bundle_path` names the mounted file

#### Scenario: The configuration states another bundle path

- **WHEN** a release sets the CA bundle option and its agent configuration states a different `ca_bundle_path`
- **THEN** rendering fails naming both paths

#### Scenario: The option is set without a payments section

- **WHEN** a release sets the CA bundle option and its agent configuration has no `[Settlement.arkhai_payments]` section, or an empty one
- **THEN** rendering fails naming the section, and the chart creates no payments configuration

#### Scenario: The option is unset

- **WHEN** a release leaves the option unset
- **THEN** no bundle is mounted and the chart adds no `ca_bundle_path`

### Requirement: A storefront's secrets reach it through its secret overlay

A storefront's payments key, dispute credentials and wallet key MUST reach it as settings in its secret overlay (`storefront.secrets.toml`, or the API-credit storefront's secret layer), which a deployment supplies from a Secret, never as an environment variable its configuration names and never in a chart's public `config`. The storefront charts MUST offer no option that exposes a payments key as an environment variable, and their values schema MUST refuse in `config`, in any spelling and as null, the payments key `[Settlement.arkhai_payments].api_key`, the variable reference `[Settlement.arkhai_payments].api_key_env`, and every `[[DisputeCredential]]` entry. A static test MUST hold every committed storefront configuration — chart values and examples, Compose stacks' storefront files, development and lane configuration, and committed examples — to stating no `api_key_env`, under `[Settlement.arkhai_payments]` or in a `[[DisputeCredential]]` entry; a buyer's configuration is outside it.

#### Scenario: A storefront is configured for payments

- **WHEN** a release configures a storefront for Arkhai payments
- **THEN** its payments key is `[Settlement.arkhai_payments].api_key` in the runtime Secret's overlay, and its pod environment carries no payments variable

#### Scenario: The public configuration states a payments key

- **WHEN** a release's agent `config` states `[Settlement.arkhai_payments].api_key`
- **THEN** the values schema refuses it before anything renders

#### Scenario: The public configuration names a payments key's variable

- **WHEN** a release's agent `config` states `[Settlement.arkhai_payments].api_key_env`
- **THEN** the values schema refuses it before anything renders, and the rest of the payments section is accepted

#### Scenario: The public configuration states a dispute credential

- **WHEN** a release's agent `config` states a `[[DisputeCredential]]` entry, whether with its `api_key`, with an `api_key_env`, or with neither
- **THEN** the values schema refuses it before anything renders: the whole entry, its token included, belongs in the secret overlay

#### Scenario: A storefront offers only payments

- **WHEN** a release configures a storefront with payments and with Wallet, Chains and Alkahest removed and RPC off
- **THEN** the chart renders it with the payments configuration and the CA bundle, and nothing for the removed settings

#### Scenario: A committed storefront configuration names a payments key's variable

- **WHEN** a committed storefront configuration, such as a Compose stack's storefront file or a development secret overlay, states `api_key_env` for its payments key or a dispute credential
- **THEN** the static test fails, naming the file and the key, while a buyer's committed `api_key_env` passes

### Requirement: The local release rehearses a deployment's payments interface

The local Helm release MUST configure payments through the same values a deployment supplies — the agent's payments configuration, the runtime secret overlay and the CA bundle option — and MUST NOT use `development_auth`. Its deploy target MUST enable the payments double's and the mediation double's subcharts, which release values never enable, once per namespace, and the local deployment MUST supply the seller token in each storefront's runtime secret overlay, the VM storefront's dispute credential for the mediation double its registry recommends in that storefront's overlay, with its `ca_bundle_path` naming the file the chart mounts the CA bundle as, and the CA ConfigMap from the committed development fixtures by default, through its out-of-band step for local Secrets rather than through chart values. Each double's subchart MUST take its server certificate and key from a named existing Secret when one is given.

#### Scenario: The local release is deployed

- **WHEN** the local deploy target installs the release
- **THEN** the payments double and the mediation double run, the storefronts are configured for payments through the deployment-facing values, the VM storefront's secret overlay holds its credential for the mediation double with the chart's CA file as its `ca_bundle_path`, the release's Helm tests check Bob's mediation configuration against the mediation double, and no storefront uses development authentication

#### Scenario: A deployment supplies its own TLS

- **WHEN** a release names an existing Secret for a double's server certificate and key
- **THEN** that double serves with that Secret's material rather than the committed files

#### Scenario: The copied dispute credential names the chart's CA file

- **WHEN** the local deployment's out-of-band step copies the VM storefront's dispute credential from its Compose secret overlay
- **THEN** the copy's `ca_bundle_path` is the file the storefront chart mounts the CA bundle as, not the Compose stack's path

### Requirement: A storefront checks its payments access from its own container

Each storefront CLI MUST offer `check-payments --account <id>`, which loads the storefront's configuration as the running storefront does, reads the named account's balance through the payments kit with the storefront's own key and configured trust, prints one JSON outcome containing no credential, and exits nonzero naming the failing step: configuration, credential, transport, or the service's refusal code. The storefront charts MUST offer a Helm test that runs it directly, not through the storefront's entrypoint, with the storefront's image, configuration and secrets mounts, identity credential, and CA bundle mount, rendered from the same chart definitions as the storefront Deployment, and without the storefront's data volume, health probes, or network-overlay capabilities and device.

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

### Requirement: A stack's configuration lives in committed files

Every Compose stack the repository runs — each end-to-end lane — MUST take its configuration from committed overlay, profile and secret-overlay files. The repository MUST ship no Compose stack its end-to-end lanes do not run: an operator deploys through the charts. A Makefile MAY choose which configuration loads, such as the provisioning mode, the runner's profiles, or a release candidate's image suffix, and MUST NOT generate or carry configuration values. A base or domain Compose file MUST carry only values its topology fixes; a deployment's own binds and values MUST be in its overlay, and a base file MUST NOT give a credential or definition document a committed fallback.

#### Scenario: A lane stack is brought up

- **WHEN** a lane target brings its stack up
- **THEN** it names only the lane's Compose files, the run's provisioning mode and, in release-image mode, the candidate's image suffix, and every value the stack reads is in a committed file

#### Scenario: A base stack runs without its overlay

- **WHEN** an operator brings up a base stack file without an overlay binding its credentials
- **THEN** the services that need them refuse to start, and no committed development value is used

### Requirement: The registry reads profile-shaped env files

The registry MUST load, after its default dotenv files, `config-<profile>.env` from `CONFIG_DIRECTORY` for each entry of `ACTIVE_PROFILES` in order, a later file overriding an earlier one and the process environment overriding every file. Its filter specification path MUST be a setting those files can carry, and the filter specification loader MUST resolve its default path from that setting, the packaged specification when it is unset. The registry chart MUST render its settings from its values into a ConfigMap profile mounted under `CONFIG_DIRECTORY`, MUST take secret settings as a profile from a named existing Secret (`secretProfile`), MUST refuse the retired `auth.bootstrapKeySecret` and `auth.adminKeySecret` naming `secretProfile`, and MUST set as container environment only the two resolver variables.

#### Scenario: A lane registry layers a lane profile

- **WHEN** a registry runs with `ACTIVE_PROFILES` naming its own profile and then a lane profile
- **THEN** it takes its identity and descriptor from the first file and the lane's recommended dispute authorities from the second

#### Scenario: A profile selects the filter specification

- **WHEN** a registry's profile names a filter specification path and no `REGISTRY_FILTER_SPEC_PATH` process variable is set
- **THEN** the registry loads and serves that specification, not the packaged default

#### Scenario: The registry chart renders a release

- **WHEN** the registry chart renders a release with a `secretProfile`
- **THEN** the Deployment's environment holds only `CONFIG_DIRECTORY` and `ACTIVE_PROFILES`, the rendered and secret profiles are mounted under the configuration directory, and both are named in `ACTIVE_PROFILES`

#### Scenario: A values file uses a retired key Secret

- **WHEN** a release's registry values set `auth.adminKeySecret` or `auth.bootstrapKeySecret`
- **THEN** rendering fails naming `secretProfile`

### Requirement: Identity cutover is coordinated and fails closed

Versioned buyer run logs MUST have an explicit migration path. Authorities MUST reject old schema, old signature versions, drift, ambiguous principals, or partially migrated state; production cutover MUST quiesce authenticated mutations until all required authorities and clients report the new identity capability.

#### Scenario: One authority remains on the old signature contract

- **WHEN** deployment readiness detects a registry, storefront, service peer that lacks the pinned identity version
- **THEN** the affected workflow remains unavailable rather than downgrading or submitting a legacy proof

### Requirement: One migration mechanism serves every stateful service

Every stateful service MUST expose a packaged migration command named for its service command with a `-migrate` suffix, such as `market-storefront-migrate`, that applies its chain, and a `--check` mode that reports the startup check's result and the pending or unknown migration IDs, changes nothing, and exits successfully only for a compatible database. A deployment MUST run the command before the application: a chart as an init container from the application's image with the application's configuration and data volume, and Compose as the command followed by the application in one container. The in-house services MUST apply their chains through one shared migration engine; the registry MUST keep Alembic behind the same command, check result, and refusal message.

#### Scenario: An operator previews an upgrade

- **WHEN** an operator runs a service's migration command with `--check` against a database behind the new image's chain
- **THEN** it lists the pending migration IDs, changes nothing, and exits unsuccessfully

#### Scenario: A storefront under Compose has pending migrations

- **WHEN** a storefront container starts under Compose over a database behind its chain
- **THEN** its migration command applies the pending migrations and the storefront starts only after it succeeds

#### Scenario: The registry refuses a database behind its head

- **WHEN** the registry starts against a database whose Alembic revision is not its script head
- **THEN** startup fails without mutating the schema, naming the registry's migration command and both revisions, in the same form as every other service's refusal

### Requirement: A chain begins at its supported baseline

Each in-house chain MUST begin with baseline migrations, one for each package whose tables its database's startup builds, whose bodies are fixed DDL. The baselines of compute provisioning, the VM storefront, the bare-metal storefront, the API-credit storefront, and the API-credit service MUST reproduce the schema the marketplace v0.3.0 release builds at startup, the API-credit service's but for one index the site ledger's baseline names, which that release left out and a migration after the baseline creates on an adopted database; the registry's chain MUST begin with one Alembic baseline revision reproducing its v0.3.0 schema. Every service's migration command MUST adopt a database its floor release ran on — one that records every migration the floor release's chain recorded and none of the chain's baselines, or, for the registry, one at its floor revision — whatever else it records: in one transaction, without running the baselines, it MUST remove every recorded ID its chain does not list and record the baselines, then apply the migrations after the baseline. A database recording some but not all of its floor's migrations and none of the chain's baselines, or, for the registry, at a revision of its history before its floor, MUST be refused as unsupported, naming the floor release and the migrations it lacks, saying the command cannot tell an older database of the service's own from another service's sharing its history, and directing the operator, once the database is confirmed as the service's, to upgrade it through the floor release first, never to a fresh database. A non-empty database the chain did not build that records none of its floor's migrations MUST be refused as unsupported, as not the service's database. A defect in data or schema a supported database carries MUST be repaired by an ordinary migration after the baseline, so that an adopted database is one the release can serve; a table an earlier release created that the release no longer reads MUST be dropped by such a migration where present. The tables and indexes the v0.3.0 release created outside its chain — when a store opened, or after the chain in the storefront's constructor — MUST be created by one such migration, which alone among migrations tolerates objects that already exist, since a v0.3.0 database may or may not hold them.

#### Scenario: A fresh database is migrated

- **WHEN** a service's migration command runs against an empty database
- **THEN** the baselines and every later migration run, producing the baseline schema followed by the later migrations

#### Scenario: A v0.3.0 database is adopted

- **WHEN** a service's migration command runs against a database that recorded every migration of the v0.3.0 chain, or, for the registry, one at its floor revision
- **THEN** it records the baselines as applied without running them, removes the v0.3.0 records, and applies the migrations after the baseline

#### Scenario: A database that reached v0.3.0 by upgrading is adopted

- **WHEN** the VM storefront's migration command runs against a database an earlier release built and v0.3.0 then ran on, which records every migration of the v0.3.0 chain and migrations v0.3.0 no longer lists
- **THEN** it adopts the database, removing the v0.3.0 records and every other record the chain does not list, records the baselines without running them, applies the migrations after the baseline, keeps the database's rows, and leaves the same recorded migrations as a fresh database and the same schema, apart from the position of columns the floor release appended to a table an earlier release created

#### Scenario: A v0.3.0 storefront database never opened a store's tables

- **WHEN** a VM storefront database that recorded every migration of the v0.3.0 chain lacks the deal-servicing tables because no deal was ever delivered, and its migration command runs
- **THEN** it adopts the database, and the migration after the baseline creates the missing tables and indexes, leaving those that exist unchanged

#### Scenario: A database older than v0.3.0 is refused

- **WHEN** the migration command runs against a database that records some of the migrations the v0.3.0 chain recorded but not all, and none of its chain's baselines
- **THEN** it changes nothing and refuses the database as unsupported, naming marketplace 0.3.0 and the missing migrations, saying it cannot tell an older database of its own from another service's, and directing the operator, once the database is confirmed as the service's, to upgrade it through marketplace 0.3.0 first, then to this release

#### Scenario: Another storefront's database is refused

- **WHEN** the VM storefront's migration command runs against a database the v0.3.0 bare-metal storefront built, which records migrations the two storefronts share and lacks others of the VM storefront's floor
- **THEN** it changes nothing, does not adopt the database, and refuses it as unsupported with the same conditional direction, naming the VM storefront's floor migrations the database lacks

#### Scenario: A ledger recording none of the floor's migrations is refused

- **WHEN** a service's migration command runs against a database that records migrations, none of them its chain's baselines or its floor's
- **THEN** it changes nothing and refuses the database as unsupported, saying the command did not build it, and directs the operator neither to a fresh database nor to an upgrade

#### Scenario: A v0.3.0 API-credit database is adopted

- **WHEN** the API-credit storefront's or service's migration command runs against a database the v0.3.0 release's API-credit storefront or service built
- **THEN** it records the baselines as applied without running them, removes the v0.3.0 records, and applies the migrations after the baseline, keeping the database's rows

#### Scenario: The API-credit pair upgrades in order

- **WHEN** a Compose deployment holding a v0.3.0 API-credit storefront database and service database is upgraded to this release
- **THEN** the service's migration command runs first, the storefront's runs only once the service has migrated and is healthy, and a failed service migration leaves the storefront's database unchanged and the storefront not started

#### Scenario: An API-credit database is refused

- **WHEN** the API-credit storefront's or service's migration command runs against a database that records some of the migrations its v0.3.0 floor recorded but not all, and none of its chain's baselines
- **THEN** it refuses the database as unsupported, changes nothing, and directs the operator, once the database is confirmed as the service's, to upgrade it through marketplace 0.3.0 first

#### Scenario: A database the chain did not build is refused

- **WHEN** a service's migration command runs against a database holding tables but recording no migrations
- **THEN** it changes nothing and refuses the database as unsupported, saying the command did not build it, and directs the operator neither to a fresh database nor to an upgrade

#### Scenario: A table an earlier release created is dropped

- **WHEN** a bare-metal storefront database an earlier release built and v0.3.0 then ran on holds `bare_metal_hosted_lifecycle`, and its migration command runs
- **THEN** it adopts the database, and a migration after the baseline drops the table and its rows

### Requirement: A migration and its record commit together

The shared migration engine MUST apply each migration and record its ID in one transaction, so that a failed migration leaves the migrations before it recorded and itself neither applied nor recorded.

#### Scenario: A migration fails partway through a chain

- **WHEN** a migration raises after earlier migrations in the same run succeeded
- **THEN** the earlier migrations stay recorded, the failed one leaves no schema change and no record, the command exits unsuccessfully naming it, and application startup reports the database behind with that migration pending

### Requirement: Opening a store changes no schema

A service MUST NOT issue DDL outside its migration chain. Constructing a database client, opening a store, or starting the application MUST leave the database's schema unchanged.

#### Scenario: A storefront opens its stores on a migrated database

- **WHEN** a storefront starts and opens its database client and every store it composes against a database its migration command has migrated
- **THEN** the database's tables, columns, indexes, and triggers are the same before and after

### Requirement: Composition-owned migration ordering

A concrete storefront composition MUST declare its chain from the shared core storefront's migrations, the migrations of each kit it composes that owns tables, and its domain's migrations, in a deterministic declared order, and MUST expose one compatibility result to its application startup.

#### Scenario: Domain migration fails

- **WHEN** shared migrations succeed but a composition-specific migration fails
- **THEN** application startup does not begin and the failure identifies the unsuccessful migration without claiming a compatible chain

### Requirement: A storefront checks its mediation configuration from its own container

The VM, bare-metal and API-credits storefront CLIs MUST each offer `check-mediation --origin <authority>`, through one function of the mediation kit, which loads the storefront's configuration as the running storefront does, selects the dispute credential for the named authority, makes one authenticated read through the mediation kit with that credential's token and configured trust, then reads the authority's public description and compares it with the rule system the storefront's options under that authority would name, prints one JSON outcome containing no credential, and exits nonzero naming the failing step: configuration, credential, transport, the authority's refusal code, the registry whose recommendation it could not read, or the rule system. It MUST fail at the rule-system step where the authority does not hold the name, naming it and the default its cases would take; otherwise the outcome MUST state the rule system a case would take, the one named or the authority's default where none is, and whether its chain holds the mechanical rules, whose absence is not a failure. For an authority the storefront does not offer, the outcome MUST say so and state no rule system. Where the storefront takes the authority from a registry's recommendation, the check MUST read that registry as the running storefront does. It MUST fail at the configuration step where the description names another authority than the storefront's entry, `params` included. It MUST assert nothing else about either read's answer and MUST change no state at the authority, and publication MUST NOT depend on it. The VM storefront chart MUST offer a Helm test that runs it directly, not through the storefront's entrypoint, for an agent with a dispute credential and a named authority to check, with the storefront's image, configuration and secrets mounts, identity credential and CA bundle mount, rendered from the same chart definitions as the storefront Deployment, and without the storefront's data volume, health probes, or network-overlay capabilities and device. Helm validation MUST run each such test and count it passed only on its pod's own exit status of 0.

#### Scenario: The storefront can reach its dispute authority

- **WHEN** an operator or Helm validation runs `check-mediation` for the authority a configured storefront's dispute credential names
- **THEN** it prints an `ok` outcome naming the authority's origin and exits zero, whatever the authenticated read returned

#### Scenario: The copied credential names a CA file the pod lacks

- **WHEN** the dispute credential's `ca_bundle_path` names a file that is missing, unreadable or malformed
- **THEN** the check prints a `failed` outcome naming the configuration step, before any request, and exits nonzero

#### Scenario: The storefront does not trust the authority's certificate

- **WHEN** the credential's CA bundle does not cover the certificate the authority's origin serves, or the origin does not resolve
- **THEN** the check prints a `failed` outcome naming the transport step and exits nonzero

#### Scenario: The credential's token cannot be resolved

- **WHEN** the dispute credential names its token by a variable the storefront's environment does not set
- **THEN** the check prints a `failed` outcome naming the credential step, before any request, and exits nonzero

#### Scenario: The authority refuses the storefront's token

- **WHEN** the authority refuses the read, as for a token it does not accept
- **THEN** the check prints a `failed` outcome naming the refusal step with the authority's error code and exits nonzero

#### Scenario: The storefront names no credential for the authority

- **WHEN** no dispute credential in the storefront's configuration names the given origin
- **THEN** the check prints a `failed` outcome naming the configuration step and exits nonzero

#### Scenario: The authority does not hold the rule system

- **WHEN** the storefront's entry for the authority states a `rule_system` the authority's description does not list
- **THEN** the check prints a `failed` outcome naming the rule-system step, the name, and the default rule system its cases would take, and exits nonzero

#### Scenario: The rule system holds no mechanical rules

- **WHEN** the authority holds the rule system the storefront names, and no link of its chain holds the mechanical rules
- **THEN** the check prints an `ok` outcome naming the rule system and stating that it holds none, and exits zero

#### Scenario: The storefront names no rule system

- **WHEN** the storefront's entry for the authority states no `rule_system`
- **THEN** the check prints an `ok` outcome naming the authority's default rule system and whether it holds the mechanical rules

#### Scenario: The storefront no longer offers the authority

- **WHEN** the storefront holds a dispute credential for an authority that neither its entries nor its registries offer, and the authenticated read succeeds
- **THEN** the check prints an `ok` outcome stating that the storefront's options do not name the authority, and exits zero

#### Scenario: The recommending registry cannot be read

- **WHEN** the storefront has no entry of its own for the authority and its registry cannot be read
- **THEN** the check prints a `failed` outcome naming the registry step and exits nonzero, since the rule system its options would name is unknown

#### Scenario: A registry's recommendation is malformed

- **WHEN** the storefront has no entry of its own for the authority and its registry answers with a recommendation the storefront cannot read
- **THEN** the check prints a `failed` outcome naming the registry step and that registry, not the storefront's configuration, and exits nonzero

#### Scenario: The entry is not the authority's

- **WHEN** the authority's description names another account, record key or `params` than the storefront's entry
- **THEN** the check prints a `failed` outcome naming the configuration step and exits nonzero

#### Scenario: A bare-metal or API-credits seller checks its authority

- **WHEN** an operator runs `check-mediation` through the bare-metal or the API-credits storefront's CLI
- **THEN** it makes the same reads and prints the same outcomes as the VM storefront's

### Requirement: Continuous integration publishes nothing

A workflow MUST NOT upload an artifact to a public channel, a package or image registry,
or a release page, and MUST NOT hold a credential that could. Continuous integration
builds and tests, including building the wheelhouse and resolving every declared
distribution against it. The packaging check MUST refuse a workflow that declares no
top-level `permissions:`; that grants `id-token: write`, `packages: write`,
`attestations: write` or `contents: write`; that references a secret other than
`GITHUB_TOKEN`; or that contains a named publishing step. No workflow is excepted.

#### Scenario: A change is merged

- **WHEN** a change merges to the default branch
- **THEN** no workflow publishes anything

#### Scenario: A release tag is pushed

- **WHEN** a `marketplace-v*` tag is pushed
- **THEN** no workflow builds or publishes an artifact for it

#### Scenario: A workflow gains an upload step

- **WHEN** a workflow contains a step that publishes to PyPI, npm, an image registry or a
  GitHub release
- **THEN** the packaging check fails and names the workflow and the step

#### Scenario: A workflow gains a publishing credential

- **WHEN** a workflow grants `id-token: write` or `contents: write`, or references a
  secret other than `GITHUB_TOKEN`
- **THEN** the packaging check fails and names the workflow and the credential

### Requirement: One declaration of release components

The distributions, service images, chart and binary a marketplace release comprises, and
the development images a build's validation runs, MUST have exactly one declaration,
`manifests/release-components.json`. Its release components MUST be only what a release
ships; development images are listed apart and are not release components. A package
whose bytes a load cannot store under the revision MUST NOT be a release component. Every
category MUST be present except the npm package's, which is absent until the package is
declared and MUST NOT be present and empty; a reader MUST refuse a missing or unknown
category and a duplicated entry. Each image MUST be declared by its published name and its
local build name. The load and its stages, the lanes' release-image check and image pull,
and the binary build MUST read it, and the packaging check MUST refuse a second list of
components or development images in a workflow, the load's targets or a lane target.

#### Scenario: A component is added

- **WHEN** a service image or distribution joins the release
- **THEN** one declaration is edited beside the component's own build, the load stores it
  without a second edit, and the packaging tests fail while the load's build does not
  build it

#### Scenario: A publish target names its own list

- **WHEN** the load, one of its stages or a workflow lists distributions, images, the
  chart or the binary itself
- **THEN** the packaging check fails and names it

### Requirement: Every declared image's build writes its revision tag

A build with no image suffix MUST tag each declared image as `arkhai:<local>-<rev9>`
beside its bare tag, where `<rev9>` is the nine-character revision of HEAD. Every
Makefile that computes a revision MUST compute it with `git rev-parse --short=9`, and the
packaging check MUST refuse a `git rev-parse --short` without `=9` in any Makefile.

#### Scenario: A declared image is built

- **WHEN** any declared image is built with no image suffix
- **THEN** its local revision tag exists and names the built image

#### Scenario: A Makefile abbreviates the revision by Git's default

- **WHEN** a Makefile computes a revision with `git rev-parse --short` and no length
- **THEN** the packaging check fails and names the Makefile

### Requirement: The chart names no release

The deployment chart's version MUST follow the chart's own semver and change only when
the chart's packaged files change. Its default values MUST NOT name a release version, a
revision-suffixed tag or a digest, and a chart MUST NOT declare an `appVersion`. Each of
the deployment chart's dependency entries MUST name its subchart's own version.

#### Scenario: A subchart's version changes

- **WHEN** a subchart's `Chart.yaml` version differs from the version the deployment
  chart's dependency entry names for it
- **THEN** the chart's tests fail and name the subchart

#### Scenario: Two releases share an unchanged chart

- **WHEN** two marketplace releases are cut and the chart did not change between them
- **THEN** both bills of materials name the same chart version and content digest

#### Scenario: The chart's defaults are rendered

- **WHEN** the chart is rendered with its default values
- **THEN** no image reference carries a semver-shaped tag, a revision suffix or a digest

### Requirement: Wheels build with a pinned backend

The wheel build backend MUST be pinned exactly in one root declaration beside
`.python-version`, which every build target applies, and every build target MUST export
`SOURCE_DATE_EPOCH` as the root declaration `.source-date-epoch` holds it, `1580601600`.
The packaging check MUST refuse a project with any `[build-system]` requirement that
declaration does not pin, a Makefile running `uv build` that does not export
`SOURCE_DATE_EPOCH` from `.source-date-epoch`, and a `.source-date-epoch` holding anything
but a non-negative integer.

#### Scenario: A project declares an unconstrained build requirement

- **WHEN** a project's `[build-system]` requires a backend or plugin the root declaration
  does not pin
- **THEN** the packaging check fails and names the project and the requirement

#### Scenario: The pin moves

- **WHEN** the pinned backend version changes
- **THEN** every declared wheel's bytes change, and the version check refuses each
  distribution whose version was not bumped

#### Scenario: The environment sets another timestamp

- **WHEN** a wheel is built by its target with another `SOURCE_DATE_EPOCH` in the outer
  environment
- **THEN** the wheel's SHA-256 is the one built without it

#### Scenario: A Makefile builds a wheel without the timestamp

- **WHEN** a Makefile runs `uv build` without exporting `SOURCE_DATE_EPOCH` from
  `.source-date-epoch`, or exports a literal value
- **THEN** the packaging check fails and names the Makefile

### Requirement: A version changes when its contents change

`make check-release-versions` MUST read the bill of materials at every `marketplace-v*`
tag carrying one, except the tag being checked, in layout 1 or 2, and refuse a layout it
does not know. It MUST refuse a wheel whose distribution and version an earlier record
names with a different SHA-256, and a chart whose version an earlier record names with
another identity: a layout-1 record's content digest, computed over the package's files, or
a layout-2 record's package SHA-256. A layout-2 record as its subject MUST be refused
against a layout-1 record naming the same chart version, telling the user to bump the
chart, since the check cannot compute the content digest offline from a record. Its subject is the chart package `PACKAGE=` names,
with the wheelhouse, or with `TAG=` that tag's own bill of materials; it MUST NOT pack a
chart or need a build at the cut. A load MUST run it on every build, committed or not, over
the package it stores. With no other bill of materials it MUST pass and say so. It
compares the release tags the checkout holds, and its result MUST name every tag it
compared, on a refusal as on a pass. It guards the versions recorded releases name and reads no package registry or
store.

#### Scenario: A wheel changed without a version bump

- **WHEN** a built wheel has the previous release's version and different bytes
- **THEN** the check fails and names the wheel

#### Scenario: An older version is reused with different bytes

- **WHEN** a built wheel has a version released two releases earlier, absent from the
  previous release, with different bytes
- **THEN** the check fails and names the wheel and the release that recorded it

#### Scenario: The chart changed without a version bump

- **WHEN** the packaged chart has a layout-1 record's version and a different content
  digest, or a layout-2 record's version and a different SHA-256
- **THEN** the check fails and names the chart

#### Scenario: A chart version spans both layouts

- **WHEN** the check runs with `TAG=` on a layout-2 record whose chart version a layout-1
  record also names
- **THEN** the check fails, names the chart, the version and the layout-1 record, and says
  to bump the chart

#### Scenario: The check runs at the cut

- **WHEN** the release's tag exists locally and the check runs against it
- **THEN** it compares the tag's own bill of materials with every other release's,
  without building, and never with itself

#### Scenario: One earlier record matches and another conflicts

- **WHEN** a built wheel matches one earlier record and conflicts with another
- **THEN** the check fails, names the conflicting record, and names every tag it compared

#### Scenario: No earlier release carries a record

- **WHEN** no `marketplace-v*` tag carries a bill of materials
- **THEN** the check passes and says that no earlier record exists

### Requirement: A marketplace release is recorded by a tagged commit on its release branch

A marketplace release MUST be recorded as a `releases/<semver>` branch at a
default-branch commit, one commit on it adding only `manifests/release-bom.cdx.json`, and
a `marketplace-v<semver>` tag on that commit. `make check-release-record` MUST accept a
record in layout 1 or 2 and refuse a record of any other shape, one whose source revision
is not the branch point or whose version is not the tag's, one whose components are not
exactly the release components the declaration at the branch point declares, each once,
a layout-2 record with `arkhai:uncommitted` = `true` or no well-formed `arkhai:inventory`,
and one the version check refuses with the record as its subject.

#### Scenario: A well-formed record is checked

- **WHEN** the tag's commit adds only the bill of materials on a release branch cut at a
  default-branch commit, and the document names every declared component
- **THEN** the record check passes

#### Scenario: The release commit changes another file

- **WHEN** the tag's commit changes any path besides the bill of materials
- **THEN** the record check fails and names the path

#### Scenario: The release branch has grown past its record

- **WHEN** a `releases/<semver>` branch, locally or as any remote-tracking branch, is at a
  commit other than the tag's
- **THEN** the record check fails and names the branch and its commit

#### Scenario: The record names an undeclared or duplicated component

- **WHEN** the bill of materials names a component the declaration does not declare, a
  development image, or one component twice
- **THEN** the record check fails and names each such component

#### Scenario: The record comes from an uncommitted build

- **WHEN** a layout-2 record states `arkhai:uncommitted` = `true`
- **THEN** the record check fails and says an uncommitted build is never released

### Requirement: The release bill of materials holds content identities only

The bill of materials MUST be CycloneDX 1.6 in layout 1 or 2, layout 2 being as the
`build-inventory` capability states it, read under this repository's profile: subject
`marketplace`, the public vcs link, OCI namespace `arkhai`, npm group `@arkhai` and platform
`linux/amd64`. Its subject carries the
release semver, the layout and the full source revision; a layout-2 record also carries
`arkhai:uncommitted` = `false` and `arkhai:inventory`, the digest of the inventory it was
derived from, with its `dev-image` components dropped. Each wheel carries its version and
SHA-256, each image its manifest digest, the chart its version and, in layout 1, the
content digest of its packaged files or, in layout 2, its package's SHA-256, the binary its
SHA-256, and a declared npm package its version and the SHA-512 of its tarball. A layout-2
document's dirty names MUST follow its `arkhai:uncommitted` as `build-inventory` states,
and the record checks MUST refuse every document its reader refuses. It MUST NOT name a
registry host, project or path; the record check refuses any field or URL its layout does
not admit.

#### Scenario: A bill of materials names a registry

- **WHEN** the release commit's bill of materials carries a purl with a `repository_url`
  or any URL but the repository's public vcs link
- **THEN** the record check fails and names the component

#### Scenario: A committed record names dirty artifacts

- **WHEN** a layout-2 record states `arkhai:uncommitted` = `false` and names an image tagged
  `<name>-<rev9>-dirty` or a chart versioned with `-dirty`
- **THEN** the record check fails and names each such component

#### Scenario: A product version is assigned

- **WHEN** a release's record is derived from the inventory that ran
- **THEN** the record carries the semver on its subject and the inventory's digest, and
  every wheel and the chart keep the versions they were built with

### Requirement: A local lane can run a release candidate's images

With `RELEASE_IMAGES=1`, a local end-to-end lane MUST build no declared release image,
MUST fail naming each declared release image it runs that is missing locally as
`arkhai:<local><IMAGE_SUFFIX>`, MUST fail naming each declared release image its Compose
files run without the suffix, and MUST refuse an empty suffix. After its stack starts it
MUST record each release image it runs by published name and manifest digest, failing an
image without exactly one repo digest from a registry, a release image its Compose files
run that no running container runs, and a lane running none of the candidate's release
images. A repo digest in the local `arkhai` repository names no registry and MUST NOT be
counted. `pull-release-images`, given a registry and a
suffix, MUST pull each declared release image by its published name and the suffix, and
tag it `arkhai:<local><IMAGE_SUFFIX>`.

#### Scenario: A candidate's images are pulled for a lane

- **WHEN** `pull-release-images` runs with a registry and a candidate's suffix
- **THEN** each declared release image is present locally as
  `arkhai:<local><IMAGE_SUFFIX>`, carrying the repo digest it was pulled by

#### Scenario: A lane runs a candidate's pulled images

- **WHEN** a lane runs with `RELEASE_IMAGES=1` and the candidate's suffix, its release
  images present locally
- **THEN** it builds none of them, and its record names each by published name with the
  manifest digest its container runs

#### Scenario: A release image is missing

- **WHEN** a lane runs with `RELEASE_IMAGES=1` and one of its release images is absent
- **THEN** the lane fails before starting its stack and names the image

#### Scenario: A lane's Compose files name a release image without the suffix

- **WHEN** a lane runs with `RELEASE_IMAGES=1` and its Compose files name a declared release
  image by its bare tag
- **THEN** the lane fails before starting its stack and names the image

#### Scenario: A release image the lane runs has no running container

- **WHEN** a lane's stack is up with `RELEASE_IMAGES=1` and a release image its Compose files
  run has no running container
- **THEN** no record is written, and the lane fails naming the image

#### Scenario: A release image has only a local repo digest

- **WHEN** a release image the lane runs has repo digests only in the local `arkhai`
  repository
- **THEN** no record is written, and the lane fails naming the image

### Requirement: The release binary is the buyer CLI with every declared buyer domain

The release's `market` binary MUST freeze the same entry point as the published buyer
CLI, and MUST bundle exactly the buyer CLI and every declared distribution that
registers a `market.buyer_domains` entry point. It MUST be built in a build image pinned
by digest, from a committed lock installed as every image installs one, with every
repository distribution from the wheelhouse. The packaging check MUST refuse a binary
project whose dependencies differ from that set, naming each missing and each extra
distribution. A published distribution MUST NOT depend on the freezing tool at run time.

#### Scenario: The binary is built

- **WHEN** the release binary is built
- **THEN** `market plugins` in the build image lists every declared buyer domain

#### Scenario: A declared buyer domain is missing from the binary

- **WHEN** a declared distribution registers a `market.buyer_domains` entry point and
  the binary's project does not depend on it
- **THEN** the packaging check fails and names it

#### Scenario: The binary bundles an undeclared distribution

- **WHEN** the binary's project depends on a distribution that is neither the buyer CLI
  nor a declared buyer domain
- **THEN** the packaging check fails and names it

### Requirement: Committed configuration outside the lanes never injects time

A static check MUST refuse `"injected"` as any party's time source in committed configuration outside the lanes' own: chart defaults, the local Helm release's values, production examples and shipped presets. The local Helm release MUST run on wall time; its validation scenarios MUST run in wall mode.

#### Scenario: A production example sets injected time

- **WHEN** a chart's production example values set a storefront's `[Time] source` to `"injected"`
- **THEN** the static check fails naming the file and the party

#### Scenario: The local release is validated

- **WHEN** pre-review validation runs its scenarios against the local Helm release
- **THEN** the session reads the status of the release's storefront, provisioning service and registry and finds each on wall time, and the scenarios set no time

### Requirement: The VM storefront chart ships a production example offering on-demand and spot

The VM storefront chart MUST ship, in its chart directory's `examples/`, which the
repository publishes and the chart's package leaves out, a production example values
file whose agent settles
in `arkhai.payments.v1` in live mode, declares rate servicing for `charged` and
`returned` with no setup charge, states a finite default listing horizon, and publishes
an on-demand and a spot recurring clause whose payments clause sets
`delivery_deadline_seconds` and a dispute window covering that deadline plus the
authority's minimum filing window. The example MUST render, its
rendered storefront configuration MUST pass the storefront's startup check, and it MUST
set no injected time.

#### Scenario: The production example is rendered

- **WHEN** the chart render tests render the VM storefront chart with its production
  example
- **THEN** the render succeeds and the storefront's startup check accepts the rendered
  configuration

#### Scenario: The production example publishes both recurring options

- **WHEN** the rendered example's configuration is loaded and its recurring clauses are
  derived against a representative dispute authority advertisement under the example's
  own default listing horizon
- **THEN** an on-demand and a spot option are published, each with the clause's delivery
  deadline, a dispute window covering it plus the authority's minimum filing window, and
  the `charged` and `returned` treatments, and no clause is refused

#### Scenario: The production example withdraws rate servicing

- **WHEN** an operator removes the example's `rate_servicing` table
- **THEN** the storefront publishes no recurring option and continues servicing the rate
  deals it already holds

### Requirement: Every migration chain declares its floor

Every in-house migration chain MUST declare a floor: the release it is supported from, by name, and the migration IDs that release's chain recorded. Chains MAY declare different floors. A chain with no earlier history MUST declare the floor `0.0.0`, recording no migration, and adopts no database. The shared migration engine MUST refuse to construct a chain that declares no floor. Each refusal of a database older than the floor MUST name the floor release, the registry's included. The migration command's `--check` mode MUST list, for a database awaiting adoption, the baselines it would record, the floor release whose records it replaces, by name, every recorded migration adoption would remove beyond the floor's, and the pending migrations.

#### Scenario: A chain without a floor cannot be built

- **WHEN** a service's composition declares its migration chain without a floor
- **THEN** constructing the chain fails, so the service's migration command and its startup check cannot run

#### Scenario: A chain whose floor is 0.0.0 meets a database it did not build

- **WHEN** a chain whose floor is `0.0.0` checks a non-empty database recording none of its baselines
- **THEN** it reports the database unsupported, as not built by its migrations, and adopts nothing

#### Scenario: An operator previews adopting an upgraded database

- **WHEN** an operator runs the VM storefront's migration command with `--check` against a database an earlier release built and v0.3.0 then ran on
- **THEN** it lists the baselines to be adopted, names marketplace 0.3.0 as the floor release whose records adoption replaces, lists each recorded migration adoption would remove beyond the floor's, and the pending migrations, changes nothing, and exits unsuccessfully

### Requirement: Typed configuration metadata generates templates, validation and references

Typed configuration metadata MUST generate role-appropriate init templates, dotted-path
editing validation, environment schema fragments, and reference tables. Generated
outputs MUST be checked for drift in CI and MUST omit secret values and fields not
applicable to the role.

#### Scenario: Mechanism field changes

- **WHEN** a mechanism's typed configuration adds or removes an operator field
- **THEN** drift validation requires the applicable templates, environment schema
  fragments and reference output to change together

### Requirement: A migration that frees space is followed by compaction

A migration MAY declare that it frees space. When a migration so declared is applied to
a SQLite database, the service's migration command MUST compact the database with
`VACUUM` after applying the chain, outside any transaction, before the application
starts; the check mode MUST NOT compact. The release that introduces the version 3
request profile MUST drop the version 2 replay tables — the storefronts'
`auth_replay_reservations`, the provisioning service's
`provisioning_replay_reservations`, and the registry's `publisher_replay_reservations` —
by such a migration, or for the registry by an Alembic revision.

#### Scenario: A storefront upgrades from marketplace 0.4.0

- **WHEN** a storefront's migration command applies the migration dropping `auth_replay_reservations` to a database holding it
- **THEN** the table is gone, the database file is compacted to its remaining data, and the application starts afterwards

#### Scenario: An operator previews the upgrade

- **WHEN** the migration command runs with `--check` against that database
- **THEN** it lists the pending migration and neither drops nor compacts anything

### Requirement: The deal-lifecycle transport rows are deleted on upgrade

The deal-lifecycle routes MUST NOT keep a reservation of their own beside the admission
core's. A migration in deal-servicing's chain MUST delete the `_lifecycle_transport`
rows earlier releases wrote into `servicing_operations`, declared as freeing space, and
MUST leave every other row and every lifecycle evidence item in place.

#### Scenario: A storefront upgrades with lifecycle transport rows

- **WHEN** a storefront database holding `_lifecycle_transport` rows from marketplace 0.4.0 is migrated
- **THEN** those rows are gone, the deal's operation rows and lifecycle evidence remain, and the SQLite file is compacted after the chain applies

### Requirement: The authenticated-request replay table belongs to its kit

The authenticated-request replay table MUST be created by migrations the
authenticated-requests kit exports, composed into each authority's chain in its fixed
order, and mirrored in the registry by an Alembic revision. Each authority MUST hold the
table in its own database.

#### Scenario: A fresh provisioning database is migrated

- **WHEN** the provisioning service's migration command runs against an empty database
- **THEN** the replay table is created by the kit's migration in the chain's order, and no table is created when a store opens

### Requirement: A load stores a build and its inventory

`make load` MUST take its destination only as `AR_PROJECT`, `AR_LOCATION`, `AR_PREFIX`
(default `$(AR_PROJECT)`), `INVENTORY_BUCKET` (default `$(AR_PROJECT)-inventories`) and
`HELM_PACK_IMAGE`, and MUST run, in order, `load-build`, `load-wheels`, `load-images`,
`load-charts`, `load-cli` and `inventory`. `load-build` MUST take a snapshot of the tree
as `git add -A` would stage it, without writing the checkout's index, holding no file
Git ignores and, for a committed tree, being the tree of the commit the build is named for,
which is HEAD as the load first read it; build the wheelhouse once in
it; run the version check; pack the chart; build the binary and every declared image
and development image in it from that wheelhouse; refuse, writing no record, an image
labelled with another wheelhouse digest or a wheelhouse whose digest moved while it
built; and write a local build record naming each artifact's identity and the load's
destination — its project, location, prefix and inventory bucket, defaults applied. Each
stage MUST
push only what the record names to its one store — the wheels to `<prefix>-wheels` as
package `<distribution>` version `<rev9>[-dirty]`, each image and development image to
`<prefix>-docker` as `arkhai:<name>-<rev9>[-dirty]` and its bare `arkhai:<name>`, the chart
to `<prefix>-helm` as an OCI chart at its version, the binary to `<prefix>-cli` as package
`market` version `<rev9>[-dirty]` — replacing only its own revision's versions, and MUST
refuse, uploading nothing, when there is no record, when HEAD or the dirty state differs
from it, when a local artifact no longer has its recorded identity, or when a destination
parameter is missing or differs from the record's, naming the parameter. A later load of the same
revision MUST leave an earlier build's images and chart in their stores, retrievable by
digest, and replaces the revision's binary and wheels. `make inventory`, run by the load
or alone, MUST refuse a destination parameter missing or differing from the record's,
`INVENTORY_BUCKET` among them, MUST write the layout-2 inventory from the record, refusing
unless every recorded artifact has been pushed with its recorded identity, and MUST store it in `INVENTORY_BUCKET` as
`inventories/simple-compute-market/sha256-<hex>.cdx.json`, where `<hex>` is the SHA-256 of
the exact file uploaded, only if no object of that name exists, with content type
`application/vnd.cyclonedx+json` and metadata `arrived-by=load`, `principal` (the account
gcloud reports at run time) and `tool-revision` (the full HEAD commit), refusing a value
holding a comma. A write whose precondition fails MUST succeed only when the object read
back hashes to its name. An inventory MUST NOT be amended. The load's stdout MUST be
exactly `OK: simple-compute-market inventory sha256:<hex>`, everything else going to
stderr, and it MUST exit non-zero when any step refuses.

#### Scenario: A clean build is loaded

- **WHEN** `make load` runs on a clean tree with every parameter
- **THEN** each declared artifact is in the store for its kind under the revision's name,
  the inventory names each by digest and is stored under its own SHA-256, and stdout is the
  one `OK:` line naming that digest

#### Scenario: The same bytes are loaded again

- **WHEN** a reload produces an inventory whose object already exists with those bytes
- **THEN** the write's precondition fails, the object read back hashes to its name, and the
  load succeeds without amending it

#### Scenario: A file Git ignores is in the tree

- **WHEN** `make load-build` runs on a tree holding a file Git ignores inside a
  package's source, where its build backend would admit it, or where an image's build
  copies from, where its ignore file would admit it
- **THEN** the snapshot the wheels and images are built from does not hold the file, and
  no wheel or image the load records holds it

#### Scenario: A commit lands while the load reads the tree

- **WHEN** `make load-build` runs on a committed tree and a commit lands after it reads
  HEAD, before it takes the snapshot
- **THEN** it builds nothing, writes no record, names both trees, and exits non-zero

#### Scenario: A stage runs after the build moved

- **WHEN** a stage runs and an image named in the build record has been rebuilt since
- **THEN** the stage uploads nothing and names the image

#### Scenario: A stage runs against another destination

- **WHEN** a stage or `make inventory` runs with a destination parameter other than the
  one the build record holds
- **THEN** it uploads nothing, names the parameter and both values, and exits non-zero

#### Scenario: A clean revision is loaded twice

- **WHEN** a committed revision is loaded, then loaded again into the same environment
- **THEN** the second inventory's binary digest differs from the first's, the first
  build's binary is no longer held, and the first build's images and chart are still held
  by their digests and its wheels with their bytes

#### Scenario: The inventory is written before every push

- **WHEN** `make inventory` runs and the build record has an artifact with no pushed digest
- **THEN** no inventory is written, and the command names the artifact and exits non-zero

#### Scenario: The load's output is read by a script

- **WHEN** `make load` succeeds
- **THEN** its stdout is exactly one line, and every phase name and tool's progress is on
  stderr

### Requirement: An uncommitted build is loadable and marked

A build MUST be uncommitted when `git status --porcelain --untracked-files=all` prints
anything. A load MUST accept an uncommitted build, record the nearest commit and
`arkhai:uncommitted` = `true` in its inventory, name its images, wheels and binary
`<name>-<rev9>-dirty` or `<rev9>-dirty`, and pack its chart at `<x.y.z>-dirty.g<rev9>`. A
committed build's inventory MUST record `arkhai:uncommitted` = `false`. Every load, clean or
uncommitted, MUST move each image's bare `arkhai:<name>` tag, which no inventory records.

#### Scenario: An untracked file is in the tree

- **WHEN** the tree holds a file Git neither tracks nor ignores
- **THEN** the build is uncommitted, and every name it owns carries `-dirty`

#### Scenario: An uncommitted build of a commit whose clean build is loaded

- **WHEN** an uncommitted build of a commit is loaded after that commit's clean build
- **THEN** the clean build's revision names, chart version and inventory are unchanged, and
  the bare tags name the uncommitted build's images

### Requirement: The chart is packed only by the declared packing build

The load MUST pack the chart only through the `build-inventory` wheel's packing contract,
by `docker run --rm --user <uid>:<gid> -e HOME=/tmp -e
SOURCE_DATE_EPOCH=0 -v <chart>:/chart:ro -v <out>:/out $(HELM_PACK_IMAGE) package /chart -d
/out`, adding `--version <x.y.z>-dirty.g<rev9>` for an uncommitted build. It MUST refuse a
`HELM_PACK_IMAGE` that is absent or names no `@sha256:` digest, and an image whose
`version` report differs from `helm/helm-build.json`'s version, commit, tree or Go,
naming the field. No other Helm command needs the packing build; `.helm-version` pins the
Helm every other command runs. A package storing a path twice, or a member path Git
ignores under the chart's directory, judged by `git check-ignore` over the package's
member paths, MUST be refused.

#### Scenario: The packing image reports another build

- **WHEN** `HELM_PACK_IMAGE`'s `version` report names a commit other than
  `helm-build.json`'s
- **THEN** the load packs nothing and names the commit

#### Scenario: The packing image is named by a tag

- **WHEN** `HELM_PACK_IMAGE` carries no `@sha256:` digest
- **THEN** the load refuses before building anything

#### Scenario: An unchanged chart is packed twice

- **WHEN** one packing image, named by its digest, packs an unchanged chart twice
- **THEN** both packages have one SHA-256

#### Scenario: A package stores a file Git ignores

- **WHEN** the packed chart stores a member path Git ignores
- **THEN** the load refuses and names the path

### Requirement: A release check is an offline command with one exit contract

`make check-release-bom BOM=`, `make check-release-versions`, `make check-release-record
TAG=`, `make chart-content-digest PACKAGE=` and `make inventory` MUST each exit 0 with one
line beginning `OK:` on stdout, or non-zero with every refusal on stderr; run bare, each
MUST refuse, saying what it needs, and change nothing.
`check-release-bom` MUST read layouts 1 and 2, hold a record to the declaration at the
record's own `arkhai:source-revision`, refusing offline when the checkout lacks that commit
and naming the fetch, and MUST refuse an inventory, a record with `arkhai:uncommitted` =
`true`, a development image, and a layout-2 record with no well-formed `arkhai:inventory`.
None of the four checks reads a store or needs credentials, and each MUST run under the host's
plain `python3`, reading layout 2 through the `build-inventory` wheel's source in the
checkout, with nothing built or installed first.

#### Scenario: An inventory is offered as a record

- **WHEN** `check-release-bom` reads a layout-2 document whose subject has no version
- **THEN** it exits non-zero and says the document is an inventory, not a record

#### Scenario: A record's source revision is not in the checkout

- **WHEN** `check-release-bom` reads a record whose source revision the checkout lacks
- **THEN** it exits non-zero, names the commit and the fetch, and reads no store

#### Scenario: A check is run bare

- **WHEN** `make check-release-bom` runs with no `BOM`
- **THEN** it exits non-zero, says it needs `BOM`, and changes nothing

### Requirement: Every chart takes a pod-labels value

Every chart MUST accept `podLabels`, a map of strings defaulting to `{}`, and MUST render
`global.podLabels` merged with its own `podLabels`, its own winning, on every workload pod
it renders, the umbrella's own templates included. A chart MUST NOT set a default for
`global.podLabels`, and each subchart's schema MUST admit it, so a parent's
`global.podLabels` reaches a subchart under any parent chart. Rendering MUST refuse a key
that collides with a selector label. Helm test pods MUST NOT take pod labels.

#### Scenario: The umbrella is installed with a source revision

- **WHEN** the umbrella renders with `global.podLabels` setting `arkhai.io/source-revision`
- **THEN** every workload pod of every enabled subchart carries that label, and no Helm
  test pod does

#### Scenario: A subchart is installed alone

- **WHEN** the provisioning chart renders alone with `podLabels` setting
  `arkhai.io/source-revision`
- **THEN** its workload pods carry the label

#### Scenario: A subchart is installed under another parent

- **WHEN** a stand-in parent chart takes a subchart as a dependency and sets
  `global.podLabels`
- **THEN** the subchart's workload pods carry the label

#### Scenario: A pod label collides with a selector label

- **WHEN** `podLabels` sets a key a chart's selector labels use
- **THEN** rendering fails and names the key

### Requirement: A service's environment reads are checked in its source and definitions

A repository check MUST scan the source of every service composition root — the storefronts with the storefront packages they share and the VM negotiation package, whose policy the VM storefront runs, the provisioning service with the packages only it composes, and the API-credit service — and fail on any read of the process environment, by any import form, that is neither one of the service's resolver variables nor declared in the reading package's own `pyproject.toml`. A read is any use of the process environment, setting a variable in it and expanding the variables a string names among them. The resolver variables are `XDG_CONFIG_HOME` for a storefront, and `CONFIG_DIRECTORY` and `ACTIVE_PROFILES` for a profile-loaded service. A declaration MUST name its file, its kind, the variables it reads or the functions in which it takes the whole environment, and its reason, and its kind MUST be one of: platform metadata, an environment handed to a subprocess or read inside one from its parent, or a configuration migration's diagnostics. A whole-environment read in a function its file's declaration does not name MUST fail, and a declaration that matches no read MUST fail. The registry is exempt until it reads its configuration through the shared configuration loader. A project the check scans, or the exempt registry's, that does not exist MUST fail.

Static configuration tests MUST hold every committed Compose stack of those services to setting only their resolver variables, and each of their images to setting, in its Dockerfile's runtime stage, only its resolver variables and `PATH`, beside the chart render tests. Conformance is a check of source and definitions, never a runtime refusal: a service MUST NOT refuse to start because a value reached it through its environment.

#### Scenario: A service reads an undeclared setting from its environment

- **WHEN** a service's source in scope reads a variable that is neither a resolver variable nor declared for its file
- **THEN** the check fails, naming the file, the line, and the read

#### Scenario: A declared read

- **WHEN** a storefront's logging reads `K_SERVICE`, and its package declares that file's read of `K_SERVICE` as platform metadata with a reason
- **THEN** the check passes

#### Scenario: A declaration outlives its read

- **WHEN** a package declares a read for a file that no longer reads that variable, or a function that no longer takes the whole environment
- **THEN** the check fails, naming the package and the declaration

#### Scenario: A second whole-environment read in a declared file

- **WHEN** a file whose declaration names `run_step` as taking the whole environment also takes it in another function
- **THEN** the check fails, naming the file, the line, and the function, until the declaration names that function with its reason

#### Scenario: A storefront's negotiation policy reads a setting from its environment

- **WHEN** the VM negotiation package's RL policy reads its node-type count or checkpoint path from the process environment
- **THEN** the check fails, naming the file and the read, since the storefront passes those settings from its configuration

#### Scenario: A stack sets an application setting as a container variable

- **WHEN** a committed Compose stack sets a provisioning setting such as `PROVISIONING_IDENTITY__SCHEME` in the provisioning service's environment
- **THEN** the static configuration test fails, naming the stack, the service, and the variable

#### Scenario: An image bakes an application setting

- **WHEN** a service's image sets a variable other than its resolver variables and `PATH` in its runtime stage
- **THEN** the static configuration test fails, naming the image and the variable

#### Scenario: The registry reads its own profiles

- **WHEN** the check runs over a tree whose registry reads its profile-shaped env files through its own loader
- **THEN** the registry's reads are not checked, and the check reports the registry as exempt

### Requirement: The bare-metal storefront chart ships a payments example offering on-demand and spot

The bare-metal storefront chart MUST ship, beside its Alkahest production example in its
chart directory's `examples/`, which the repository publishes and the chart's package
leaves out, a payments example values file whose storefront settles in `arkhai.payments.v1` in live
mode, declares rate servicing for `charged` and `returned` with a setup charge, states a
finite default listing horizon, and publishes an on-demand and a spot recurring clause,
each pricing a setup amount, whose payments clause sets `delivery_deadline_seconds` and a
dispute window covering that deadline plus the authority's minimum filing window. The
example MUST render, its rendered storefront configuration MUST pass the bare-metal
storefront's startup check, and it MUST set no injected time.

#### Scenario: The payments example is rendered

- **WHEN** the chart render tests render the bare-metal storefront chart with its
  payments example
- **THEN** the render succeeds and the bare-metal storefront's startup check accepts the
  rendered configuration

#### Scenario: The payments example publishes both recurring options with a setup charge

- **WHEN** the rendered example's configuration is loaded and its recurring clauses are
  derived against a representative dispute authority advertisement under the example's
  own default listing horizon
- **THEN** an on-demand and a spot option are published, each with the clause's setup
  amount, its delivery deadline, a dispute window covering it plus the authority's
  minimum filing window, and the `charged` and `returned` treatments, and no clause is
  refused

#### Scenario: The Alkahest example is unchanged

- **WHEN** the chart render tests render the bare-metal storefront chart with its
  Alkahest production example
- **THEN** it renders and passes the startup check, carrying none of the payments
  example's values

## Evidence

- Configurable registry endpoints and independently composed service stacks: core buyer registry configuration plus domain Compose and Helm manifests.
- Service-owned persistence, each service's migration command and `--check`, and its startup check refusing absent, behind, ahead and unsupported databases: `provisioning/compute/service/tests/integration/test_database.py`; `domains/apicredits/service/tests/integration/test_migrations.py`; `test_migrate_command.py` and `test_store_open.py` under each storefront's `tests/integration/`; the registry's `core/registry/tests/integration/test_migrations.py` and `core/registry/tests/unit/test_migration_states.py`.
- The shared engine — classification, refusal messages, atomic recording under every transaction control, adoption, the read-only check, and `schema_snapshot`: `kit/schema-migrations/tests/unit/` and `kit/schema-migrations/tests/integration/`.
- Each chain reproducing its v0.3.0 floor fixture, adoption keeping rows, and the migrations after the baseline: `test_migration_chain.py` under `provisioning/compute/service/tests/integration/` and each storefront's `tests/integration/`, beside each service's `tests/fixtures/v0_3_0_floor/`; the shared storefront baselines against the bare-metal floor: `domains/bare_metal/storefront/tests/integration/test_shared_baselines.py`; deal servicing's store-open schema: `kit/deal-servicing/tests/integration/test_servicing_schema.py`.
- The migration init containers: `helm/charts/provisioning/tests/test_render.py`, `helm/charts/storefront/tests/test_render.py`, `helm/charts/bare-metal-storefront/tests/test_render.py`, and `helm/charts/registry/tests/test_render.py`.
- Migration reading no operational configuration, the same database migrated under two configurations to equal schema and rows: `provisioning/compute/service/tests/integration/test_migration_reads_no_configuration.py`, `domains/apicredits/service/tests/integration/test_migrations.py`, each storefront's `test_migrate_command.py`, and `core/registry/tests/integration/test_migrations.py`.
- The provisioning chart's `configFiles` rendered, mounted, and named in the profile, exact content and names, and refused names: `helm/charts/provisioning/tests/test_render.py`.
- Wheel-directory dependency resolution without parent-path UV sources: package `pyproject.toml` files and package Makefiles using `--find-links`.
- Package architecture in the packaging check: `make check-architecture`, `scripts/check_architecture_*.py`, and `scripts/tests/test_check_architecture.py`.
- Derived internal-package refresh for environments, images, and locks: `scripts/uv_project.py`, `scripts/tests/test_uv_project.py`, every `reinit` target, and every Dockerfile that copies `.dist`.
- Packaging checks: `scripts/check_uv_setup.py`, `scripts/check_locks.py`, `scripts/check_python_version.py` and their tests under `scripts/tests/`; `make check-packaging`.
- One project layout: `scripts/check_project_layout.py` and its tests; every project's `[tool.hatch.build.targets.wheel]`.
- One Python version: the root `.python-version`, the `UV_PYTHON` export in each Makefile that runs uv, and the CI step that sets it.
- Extracted compute API/worker packaging and image lifecycle: `provisioning/compute/service/pyproject.toml`, `provisioning/compute/service/Dockerfile`, and its composition, worker, and image smoke tests.
- Service environment reads, and the definitions' environments: `scripts/check_environment_reads.py` and `scripts/tests/test_check_environment_reads.py`; `scripts/tests/test_service_environments.py` over every Compose stack and service image; `scripts/tests/test_committed_storefront_secrets.py` over committed storefront configuration; and the storefront, bare-metal storefront and provisioning charts' `tests/test_render.py`.
- Explicit contribution configuration and secret-free render surfaces: `domains/vms/storefront/tests/unit/test_config_loader.py`, `test_cli.py`, `helm/charts/storefront/templates/tests/storefront-environment-test.yaml`, and Helm schema fixtures.
- Bare-metal staged-wheel/image boundary and installed contribution: `domains/bare_metal/storefront/pyproject.toml`, `domains/bare_metal/storefront/Dockerfile`, `domains/bare_metal/storefront/tests/test_package.py`, `test_import_boundaries.py`, and `test_app_composition.py`.

The registry's PostgreSQL cutover and its rollout remain proposed.
