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
source, in the VM negotiation policy a storefront runs, and in the Compose stacks and images of
the provisioning and API-credit services. Several of those stacks are operator stacks that no CI
job runs or tests, kept beside charts that do the same work.

A rule review alone enforces is how the drift happened. This change makes it a mechanical check
across the services, as `make check-architecture` makes the package layers one, and brings the
services' definitions into conformance.

## What Changes

- Add `make check-environment-reads`, run from `make check-packaging` and in a CI job of its own,
  which scans the source of every service composition root — the storefronts with the VM
  negotiation package whose policy they run, the provisioning service with its Ansible package and
  adapters, and the API-credit service — for reads of the process environment. It admits each
  service's resolver variables, and refuses any other read not declared in the reading package's
  `pyproject.toml` under `[tool.arkhai.environment-reads]`, by file — a whole-environment read by
  the function it sits in — with one of three kinds — platform metadata, an environment handed to
  a subprocess, a configuration migration's diagnostics — and a reason. The registry is exempt
  until it moves onto the shared configuration loader.
- Make the VM negotiation package's RL policy settings — its node-type count and checkpoint — a
  parameter its caller passes: the VM storefront from a `[negotiation.rl]` section of its
  configuration, which startup validates, the VM buyer from the variables it reads today. Remove
  the two settings inference never uses, and refuse the storefront's old, unread
  `[negotiation].seller_model_path`, naming its replacement.
- Have the provisioning service's loader read its two resolver variables by name rather than take
  the whole environment.
- Extend the static configuration tests so every Compose stack and image of those services sets
  only their resolver variables, and an image its `PATH`, and add one holding committed storefront
  configuration to name no variable holding a storefront's secret (`api_key_env`).
- Bring the definitions into conformance: the API-credit service's Compose stacks configure it
  through committed profiles, its lane's injected time in a lane-only profile; the VM lane
  storefronts drop `PYTHONPATH`; the images drop the variables nothing reads, the API-credit
  service's database URL moves into its stack profile, and the provisioning image's Ansible roles
  path becomes a packaged default the service writes into its environment at startup.
- Remove every Compose stack the end-to-end lanes do not run — `<root>/compose/seller.yml`,
  `<root>/compose/registry.yml` with `<root>/config.registry.env.example`, `<root>/compose/registry.dev.yml`,
  `<root>/compose/external.yml`, `<root>/core/registry/docker-compose.yml` and the full local stack
  `<root>/docker-compose.yml` — and move the seller, bare-metal seller and indexer quickstarts and the
  operator handbook onto the charts. The full local stack's remaining users, the issue-discovery
  harness, the validation runbook and the registry's README, move onto the VM lane's base and
  development files, and `make deploy-compose` and `make stop-compose` go.
- Remove the API-credit service's fallback that reads an admin key from the storefront's
  `storefront.toml` at `STOREFRONT_TOML_PATH`.
- Make the quickstarts' multi-line steps root `Makefile` targets — a seller's and a registry's keys,
  Secrets and installs, the host check and key minting — with `make test-rl` for the RL policy's
  tests, and drop the quickstarts' instructions to clone the repository.
- Install the provisioning image's Ansible collections from archives committed beside it rather than
  from Galaxy, the public-content guard admitting those archives alone.
- State the check as a `deployment-state` requirement, naming it as the enforcement of the
  storefront requirement, and bind "A stack's configuration lives in committed files" to the
  lanes' stacks alone.

## Capabilities

### Modified Capabilities

- `deployment-state`: the services' environment reads are checked in source and definitions; a
  storefront's committed configuration names no variable holding its secret; the repository's
  Compose stacks are the lanes'.

### New Capabilities

None.

## Non-Goals

- Any runtime refusal: a service never refuses to start because a value reached it through its
  environment, and the loaders' override layer stays available.
- The registry's loader, exempt until it moves onto the shared configuration loader; its Compose
  stacks are deleted, not converted.
- The buyer CLIs, the API-credit middleware and sample application, the lane doubles, the e2e
  harness, tooling, and the shared kits.
- Repairing the issue-discovery harness beyond the stack it names, which is
  `restore-issue-discovery-thin-runner`'s.
- Moving the API-credit storefront onto profiles.

## New paths

The paths this change creates, beside the script and the scripts' tests its plan names by file
in `scripts/`:

- `dev-env/apicredits/`
- `domains/apicredits/service/tests/unit/test_stack_profiles.py`
- `openspec/specs/api-credits/configuration.md`
- `provisioning/compute/service/collections/`

## Impact

- The script `check_environment_reads.py` in `scripts/` and its unit tests, a root `Makefile` target, its wiring
  into `make check-packaging`, and a job in `.github/workflows/tests.yml`.
- Declarations in the `pyproject.toml` of `domains/vms/storefront`, `provisioning/compute/service`
  and `provisioning/compute/ansible`.
- `domains/vms/negotiation`'s RL strategy and its registration, the VM storefront's
  `[negotiation.rl]` settings, packaged defaults, configuration template, retired settings and
  regenerated values schemas, the VM buyer's registrar, `domains/vms/training/README.md` and
  `rl/policy-making.md`.
- `compute_provisioning_service/config.py` and the tests calling its bootstrap.
- `tools/issue-discovery`'s configuration and the tests asserting it, `core/registry/README.md`, and
  the root `Makefile`'s `deploy-compose` and `stop-compose`.
- Static configuration tests under `scripts/tests/` for Compose environments, image environments
  and committed storefront configuration.
- Deleted: `<root>/compose/seller.yml`, `<root>/compose/registry.yml`, `<root>/compose/registry.dev.yml`,
  `<root>/compose/external.yml`, `<root>/config.registry.env.example`, `<root>/core/registry/docker-compose.yml` and
  `<root>/docker-compose.yml`, with the tests and citations reading them.
- The provisioning service's packaged `settings.toml` and its startup's environment write;
  `domains/vms/compose.yml`; `domains/apicredits/compose.yml`, `compose.apicredits-lane.yml` and
  committed profiles under `dev-env/apicredits/`.
- The Dockerfiles of the VM and API-credit storefronts, the API-credit service and the
  provisioning service.
- `apicredits_service/config.py`; the payments preflight's seller blocker text in
  `kit/arkhai-payments`; the VM storefront's values-schema docstring.
- The script `operator_release.py` in `scripts/` with its tests, and the root `Makefile`'s
  `seller-*`, `registry-*` and `test-rl` targets.
- `provisioning/compute/service/Dockerfile` and its ignore file, the archives and their test,
  `scripts/check_public_content.py` with `scripts/reviewed-binaries.toml`, and `.gitattributes`.
- Version bumps of the packages whose released behaviour changes: the API-credit service, the
  provisioning service, `arkhai-vms-negotiation` and the VM storefront, and `kit/arkhai-payments`
  for its message.

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md`
- [x] Existing subsystem specification — `openspec/specs/deployment-state/spec.md`.
- [ ] New subsystem specification
- [ ] No permanent documentation change

Beside it: `docs/guidance/repository/service-configuration.md`,
`docs/guidance/repository/packaging-checks.md`, `docs/development/DEPLOYMENT_AND_CONFIG.md`,
`docs/development/VALIDATION_RUNBOOK.md`, `docs/operator-handbook.md`, `docs/seller-quickstart.md`,
`docs/bare-metal-seller-quickstart.md`, `docs/indexer-quickstart.md`,
`openspec/specs/deployment-state/architecture.md`, `docs/guidance/repository/compose-stacks.md`,
`docs/development/TESTING.md`, `docs/release-handbook.md`'s "Compatibility to retire", and the
configuration guidance of `buyer-compute-rfqs` and `introduction-custody`; and
`openspec/specs/api-credits/configuration.md`, `docs/buyer-quickstart.md`,
`docs/guidance/repository/images.md`, `openspec/specs/market-change-workflow/README.md` and
`AGENTS.md`'s exceptions.

### Knowledge to promote

- D1: the check and the static configuration tests together enforce the rule —
  `openspec/specs/deployment-state/spec.md` and `service-configuration.md`.
- D2: the services in scope, the VM negotiation package among them, and the registry's exemption
  until it moves onto the shared loader —
  `openspec/specs/deployment-state/spec.md` and `service-configuration.md`; the scope list in the
  script.
- D3: what the check counts as a read, and that a loader names its resolver variables —
  the docstring of `check_environment_reads.py` in `scripts/`, and `packaging-checks.md`'s table of checks.
- D4: the declaration table, its three kinds, its function-keyed whole-environment reads and its
  stale-entry failure —
  `openspec/specs/deployment-state/spec.md` and `service-configuration.md`.
- D5: committed storefront configuration names no variable holding a storefront's secret —
  `openspec/specs/deployment-state/spec.md` and `service-configuration.md`.
- D6: where the check runs — `packaging-checks.md` and the `Makefile` target's comment.
- D7: an image sets only its resolver variables and `PATH`, and a subprocess's own variables are settings the
  service writes at startup — `service-configuration.md`.
- D8: the requirement and its scenarios — `openspec/specs/deployment-state/spec.md`.
- D9: no permanent destination — the implementation cadence is this change's plan.
- D10: the repository's Compose stacks are the lanes', and operators deploy through the charts —
  `openspec/specs/deployment-state/spec.md`, `DEPLOYMENT_AND_CONFIG.md`, the operator handbook and
  the three quickstarts; a local run layers the VM lane's base and development files —
  `VALIDATION_RUNBOOK.md` and `compose-stacks.md`.
- D11: the rule binds the services, not the buyer CLIs — `service-configuration.md`.
- D12: the API-credit service's stack profiles — `docs/development/DEPLOYMENT_AND_CONFIG.md`,
  "Profile-based configuration".
- D13: the API-credit service's admin key forms —
  `openspec/specs/api-credits/configuration.md` and `apicredits_service/settings.toml`'s comments.
- D14: the definition tests — `openspec/specs/deployment-state/spec.md` and
  `service-configuration.md`.
- D15: no permanent destination — the names are the check's own and need no record beyond it.
- D16: the RL policy's settings, what each value means and where each caller takes them from —
  `domains/vms/training/README.md` and the VM storefront's packaged `settings.toml` comments; the
  old checkpoint key's refusal and its retirement — `docs/release-handbook.md`, "Compatibility to
  retire".
- D17: an operator's multi-line steps are make targets — the three quickstarts,
  `VALIDATION_RUNBOOK.md`, and the `Makefile` targets' help.
- D18: the provisioning image's collections are committed archives, which the guard admits by path
  and digest — `images.md`, the collections' README, `market-change-workflow`'s README, "Public
  repository content checks", and `AGENTS.md`, "Exceptions to shared guidance".

## Dependencies

None.
