## Why

`docs/guidance/engineering/configuration.md`, with its Kubernetes form in
`docs/guidance/engineering/kubernetes.md`, requires every configuration value to reach a service
through its configuration system, with environment variables only as the loader's last-resort
override layer, and conformance judged in source and deployment definitions, never refused at
runtime; `deployment-state`'s "A storefront's configuration reaches it through its configuration
system" applies it to the storefronts. The charts are held to it by their render tests; the
source is held by nothing. The bare-metal storefront drifted to reading about twenty-six settings
from its environment without any check noticing, until `share-site-projection-state` corrected
it, and the survey this change's design took finds the same drift in the API-credit service's
source and in the Compose stacks and images of the provisioning and API-credit services.

A rule review alone enforces is how the drift happened. This change makes it a mechanical check
across the services, as `make check-architecture` makes the package layers one, and brings the
services' definitions into conformance.

## What Changes

- Add `make check-environment-reads`, run from `make check-packaging` and in a CI job of its own,
  which scans the source of every service composition root — the storefronts, the provisioning
  service with its Ansible package and adapters, and the API-credit service — for reads of the
  process environment. It admits each service's resolver variables, and refuses any other read not
  declared in the reading package's `pyproject.toml` under `[tool.arkhai.environment-reads]`, by
  file, with one of three kinds — platform metadata, an environment handed to a subprocess, a
  configuration migration's diagnostics — and a reason. The registry is exempt until it moves onto
  the shared configuration loader.
- Extend the static configuration tests so every Compose stack and image of those services sets
  only their resolver variables, and add one holding committed storefront configuration to name no
  variable holding a storefront's secret (`api_key_env`).
- Bring the definitions into conformance: the seller stack's provisioning principals move from
  container variables into a gitignored copy of a committed example a make target copies; the
  API-credit service's Compose stacks configure it through committed profiles, its lane's injected
  time in a lane-only profile; the images drop the variables nothing reads, the API-credit service's
  database URL moves into its stack profile, and the provisioning image's Ansible paths become
  settings the service writes into its environment at startup.
- Remove the API-credit service's fallback that reads an admin key from the storefront's
  `storefront.toml` at `STOREFRONT_TOML_PATH`.
- State the check as a `deployment-state` requirement, naming it as the enforcement of the
  storefront requirement.

## Capabilities

### Modified Capabilities

- `deployment-state`: the services' environment reads are checked in source and definitions; a
  storefront's committed configuration names no variable holding its secret.

### New Capabilities

None.

## Non-Goals

- Any runtime refusal: a service never refuses to start because a value reached it through its
  environment, and the loaders' override layer stays available.
- The registry, exempt until it moves onto the shared configuration loader.
- The buyer CLIs, the API-credit middleware and sample application, the lane doubles, the e2e
  harness, tooling, and the shared kits.
- Moving the API-credit storefront onto profiles.

## Impact

- `scripts/check_environment_reads.py` and its unit tests, a root `Makefile` target, its wiring
  into `make check-packaging`, and a job in `.github/workflows/tests.yml`.
- Declarations in the `pyproject.toml` of `domains/vms/storefront`, `provisioning/compute/service`
  and `provisioning/compute/ansible`.
- Static configuration tests under `scripts/tests/` for Compose environments, image environments
  and committed storefront configuration.
- `compose/seller.yml`, a committed `compose/seller-provisioning.yml.example`, its gitignored copy
  and the make target that copies it; the packaged `config-seller.yml` and `config-docker.yml` of
  the provisioning service and its startup's environment write; `domains/apicredits/compose.yml`,
  `compose.apicredits-lane.yml` and committed profiles under `dev-env/apicredits/`.
- The Dockerfiles of the VM and API-credit storefronts, the API-credit service and the
  provisioning service.
- `apicredits_service/config.py`; the payments preflight's seller blocker text in
  `kit/arkhai-payments`; the VM storefront's values-schema docstring.
- Version bumps of the packages whose released behaviour changes: the API-credit service and the
  provisioning service, and `kit/arkhai-payments` for its message.

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md`
- [x] Existing subsystem specification — `openspec/specs/deployment-state/spec.md`.
- [ ] New subsystem specification
- [ ] No permanent documentation change

Beside it: `docs/guidance/repository/service-configuration.md`,
`docs/guidance/repository/packaging-checks.md`, `docs/development/DEPLOYMENT_AND_CONFIG.md`,
`docs/seller-quickstart.md` and `docs/indexer-quickstart.md`.

### Knowledge to promote

- D1: the check and the static configuration tests together enforce the rule —
  `openspec/specs/deployment-state/spec.md` and `service-configuration.md`.
- D2: the services in scope and the registry's exemption until it moves onto the shared loader —
  `openspec/specs/deployment-state/spec.md` and `service-configuration.md`; the scope list in the
  script.
- D3: what the check counts as a read — `scripts/check_environment_reads.py`'s docstring, and
  `packaging-checks.md`'s table of checks.
- D4: the declaration table, its three kinds and its stale-entry failure —
  `openspec/specs/deployment-state/spec.md` and `service-configuration.md`.
- D5: committed storefront configuration names no variable holding a storefront's secret —
  `openspec/specs/deployment-state/spec.md` and `service-configuration.md`.
- D6: where the check runs — `packaging-checks.md` and the `Makefile` target's comment.
- D7: an image sets only its resolver variables, and a subprocess's own variables are settings the
  service writes at startup — `service-configuration.md`.
- D8: the requirement and its scenarios — `openspec/specs/deployment-state/spec.md`.
- D9: no permanent destination — the implementation cadence is this change's plan.
- D10: the seller stack's operator profile and its example — `docs/seller-quickstart.md`,
  `docs/indexer-quickstart.md`, and `compose/seller.yml`'s header.
- D11: the rule binds the services, not the buyer CLIs — `service-configuration.md`.
- D12: the API-credit service's stack profiles — `docs/development/DEPLOYMENT_AND_CONFIG.md`,
  "Profile-based configuration".
- D13: the API-credit service's admin key forms — `apicredits_service/settings.toml`'s comments and
  `DEPLOYMENT_AND_CONFIG.md`.
- D14: the definition tests — `openspec/specs/deployment-state/spec.md` and
  `service-configuration.md`.
- D15: no permanent destination — the names are the check's own and need no record beyond it.

## Dependencies

None.
