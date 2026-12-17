## MODIFIED Requirements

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

#### Scenario: An operator overrides a setting on a development cluster

- **WHEN** an operator injects a setting through the loader's environment override layer into a
  running deployment and restarts it
- **THEN** the storefront starts and applies the override

#### Scenario: The chart renders a storefront's environment

- **WHEN** the bare-metal chart is rendered, with or without its CA bundle option
- **THEN** its pod environment carries only the configuration directory, and every other
  value, the signing credential, the payments key and CA bundle path included, is in a
  mounted configuration, credential, or secret overlay file
