---
tags: [repository, configuration, kubernetes]
---

# Service configuration

What this repository's services take from their environment and their configuration,
as instances of [`configuration.md`](../engineering/configuration.md) and its forms
beside it. How the services resolve their configuration — the profile layers, the
resolver variables, the shared loader — is
[`DEPLOYMENT_AND_CONFIG.md`, "Profile-based configuration"](../../development/DEPLOYMENT_AND_CONFIG.md#profile-based-configuration).

## Application settings stay out of the environment

Application settings stay out of the environment
([`configuration.md`](../engineering/configuration.md#application-settings-stay-out-of-the-environment)):
a pod spec or a stack sets only the resolver variables of a storefront,
`XDG_CONFIG_HOME`, or of a service that loads profiles, `CONFIG_DIRECTORY` and
`ACTIVE_PROFILES`, and an image's runtime stage only those and `PATH`, which says
where its programs are. A setting a subprocess reads from its own environment is
written there by the service once, at startup: the provisioning service writes
`ANSIBLE_CONFIG`, from `ansible_cfg` or its packaged default, and
`ANSIBLE_ROLES_PATH`, from `ansible_roles_path`.

## Secrets travel in a secret profile or overlay file

**Secrets travel in a secret profile or overlay file, never in a variable the
configuration names**
([`configuration.md`](../engineering/configuration.md#secrets-travel-in-a-secret-profile-or-overlay-file)).
Here the file is a Secret-backed `config-<profile>.yml` (or the registry's
`config-<profile>.env`) added to `ACTIVE_PROFILES`, or a storefront's
`storefront.secrets.toml` overlay. On a cluster that file is a Kubernetes Secret
key, which External Secrets writes; under Compose it is a bind-mounted file.
Trust follows the same rule
([`configuration.md`](../engineering/configuration.md#trust-is-configured-where-its-client-reads-it)):
a private CA is a configured bundle path the one client that needs it reads,
such as `[Settlement.arkhai_payments].ca_bundle_path`, or a
`[[DisputeCredential]]`'s `ca_bundle_path` for that authority's client. The signing
credential is the one exception to the rule, declared in
[`AGENTS.md`, "Exceptions to shared guidance"](../../../AGENTS.md#exceptions-to-shared-guidance):
it is never a setting, but a file mounted from a Secret, whose path the service's
configuration names (a storefront's `[Identity] credential_file`, the provisioning
service's `identity.credential_file`, a registry's
`REGISTRY_AUTHORITY_CREDENTIAL_FILE`).
A buyer's `api_key_env`, in its payments section or a `[[DisputeCredential]]`, is
not a service's configuration but the buyer's own exact named-variable provider,
beside its keyring and secret-file providers (see
[`marketplace-identity`'s configuration](../../../openspec/specs/marketplace-identity/configuration.md)).

## A setting that belongs to one domain is named for it

**A setting that belongs to one domain is named for it**
([`configuration.md`](../engineering/configuration.md#a-setting-that-belongs-to-one-domain-is-named-for-it)).
The compute provisioning service reads the VM playbook from
`vm_playbook_path` and the bare-metal playbook from
`bare_metal_playbook_path`; neither has an alias. Its first startup step
refuses a configuration stating the retired `playbook_path` in any layer,
environment included, naming `vm_playbook_path`, and the
provisioning chart's values schema refuses `config.playbook_path`. The same step
refuses the retired `inventory_ini` and `inventory_path`, whatever value either
states, naming `host_definitions_path` (the operator handbook's
["Upgrading from an INI inventory"](../../operator-handbook.md#upgrading-from-an-ini-inventory)
gives the upgrade). A setting
retired because the service stopped needing it, such as
`default_pool_inventory_group` and `default_host_id`, is not refused.

## A storefront's configuration

Every configuration value of a storefront
reaches it through its configuration system
([`configuration.md`, "The configuration system carries every value"](../engineering/configuration.md#the-configuration-system-carries-every-value)).
Beside the values that select which configuration loads, a storefront takes
nothing from outside that system: its signing credential is the file its
`[Identity] credential_file` names, which the loader reads only as a path. The
storefront charts know the port their
container, probes, and Service share, and the paths of the CA bundle and the
credential file they mount, whose `ca_bundle_path` and `credential_file` they
derive. A storefront's secrets — its wallet key, a registry write token, its
payments `api_key`, its `[[DisputeCredential]]` entries — are settings in its
Secret overlay, never pod variables, so a storefront pod's environment holds only
`XDG_CONFIG_HOME`. A storefront does not refuse to start because a value reached
it through its environment, but for the retired signing-credential variable
`ARKHAI_IDENTITY_CREDENTIAL`, which it refuses, naming `credential_file`
([`configuration.md`, "A setting that belongs to one domain is named for it"](../engineering/configuration.md#a-setting-that-belongs-to-one-domain-is-named-for-it)).
Both storefront charts and the provisioning chart set
`enableServiceLinks: false`
([`kubernetes.md`](../engineering/kubernetes.md#service-links-are-off-where-a-loader-reads-a-prefixed-override-layer)),
since a Service named `storefront…` or `provisioning…` would land in the
`STOREFRONT_` or `PROVISIONING_` override layer.

## A service's environment reads are checked

Checks of the source and of the committed definitions together hold the storefronts,
the provisioning service and the API-credit service to the rules above
([`deployment-state`, "A service's environment reads are checked in its source and
definitions"](../../../openspec/specs/deployment-state/spec.md#requirement-a-services-environment-reads-are-checked-in-its-source-and-definitions)):

- `make check-environment-reads` scans the source of each service's composition root
  and of the packages holding that service's own behaviour, the VM negotiation
  package among them, since its policy runs on the seller's request path;
- the storefront charts' and the provisioning chart's render tests hold each service
  container's environment ([`chart-render-tests.md`](chart-render-tests.md)); the
  API-credit service has no chart;
- `scripts/tests/test_service_environments.py` holds each Compose stack's services,
  and each image's runtime stage;
- `scripts/tests/test_committed_storefront_secrets.py` holds every committed
  storefront configuration to naming no variable that holds a storefront's secret:
  no `api_key_env` under `[Settlement.arkhai_payments]` or in a
  `[[DisputeCredential]]`.

None is a refusal at startup. A service refuses a retired name or an invalid value,
in whichever layer states it, but never a setting for having come through its
environment: its loader's override layer stays an operator's to use.

**A read that is not a setting is declared.** A module reading its environment for
another reason is named in its project's `pyproject.toml`, under
`[tool.arkhai.environment-reads]`, with its reason and one of three kinds:
`platform`, a fact the platform sets about where the process runs; `subprocess`, an
environment handed to a subprocess or read inside one; and `migration-diagnostic`, a
configuration migration naming legacy variables still set. A read of the whole
environment is declared by the function making it, so one in a function the
declaration does not name fails until it is named there with its reason, and a
declaration matching no read fails.
A read of any other kind is a setting, and moves into the service's configuration.
The table's keys, and what counts as a read, are the check's row in
[`packaging-checks.md`, "Checks"](packaging-checks.md#checks).

Outside the checks are the registry, whose own loader reads its profile-shaped env
files, until it moves onto the shared configuration loader; the buyer CLIs, whose
environment is their user's; the kits a buyer also composes, whose reads cannot tell
a buyer from a service; and the stacks' sample app and lane doubles.
