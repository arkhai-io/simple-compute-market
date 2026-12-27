## ADDED Requirements

### Requirement: A service's environment reads are checked in its source and definitions

A repository check MUST scan the source of every service composition root — the storefronts, the provisioning service with the packages only it composes, and the API-credit service — and fail on any read of the process environment, by any import form, that is neither one of the service's resolver variables nor declared in the reading package's own `pyproject.toml`. The resolver variables are `XDG_CONFIG_HOME` for a storefront, and `CONFIG_DIRECTORY` and `ACTIVE_PROFILES` for a profile-loaded service. A declaration MUST name its file, its kind, the variables it reads or that it takes the whole environment, and its reason, and its kind MUST be one of: platform metadata, an environment handed to a subprocess or read inside one from its parent, or a configuration migration's diagnostics. A declaration that matches no read MUST fail. The registry is exempt until it reads its configuration through the shared configuration loader.

Static configuration tests MUST hold every committed Compose stack and image of those services to setting only their resolver variables, beside the chart render tests. Conformance is a check of source and definitions, never a runtime refusal: a service MUST NOT refuse to start because a value reached it through its environment.

#### Scenario: A service reads an undeclared setting from its environment

- **WHEN** a service's source in scope reads a variable that is neither a resolver variable nor declared for its file
- **THEN** the check fails, naming the file, the line, and the read

#### Scenario: A declared read

- **WHEN** a storefront's logging reads `K_SERVICE`, and its package declares that file's read of `K_SERVICE` as platform metadata with a reason
- **THEN** the check passes

#### Scenario: A declaration outlives its read

- **WHEN** a package declares a read for a file that no longer reads that variable, or no longer takes the whole environment
- **THEN** the check fails, naming the package and the declaration

#### Scenario: A stack sets an application setting as a container variable

- **WHEN** a committed Compose stack sets a provisioning setting such as `PROVISIONING_IDENTITY__SCHEME` in the provisioning service's environment
- **THEN** the static configuration test fails, naming the stack, the service, and the variable

#### Scenario: An image bakes an application setting

- **WHEN** a service's image sets a variable other than its resolver variables and `PATH` in its runtime stage
- **THEN** the static configuration test fails, naming the image and the variable

#### Scenario: The registry reads its own profiles

- **WHEN** the check runs over a tree whose registry reads its profile-shaped env files through its own loader
- **THEN** the registry's reads are not checked, and the check reports the registry as exempt

## MODIFIED Requirements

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
