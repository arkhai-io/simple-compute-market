# Design — check service environment reads

## Context

Opened 2026-10-15 from design review 02 of `share-site-projection-state` (finding §8.1), which
asked for its open question about such a check to be settled; the owner gave the check a change
of its own. That change, archived 2026-10-19, states the rule this one checks:
`deployment-state`'s "A storefront's configuration reaches it through its configuration system",
the storefront form of
[`configuration.md`, "The configuration system carries every value"](../../../docs/guidance/engineering/configuration.md#the-configuration-system-carries-every-value).
Conformance is a property of the source and the deployment definitions, judged there, never a
runtime refusal.

Half of the rule is already held. Static configuration tests render both storefront charts, the
umbrella chart and the bare-metal and lane Compose stacks, and assert that a storefront's
environment holds only `XDG_CONFIG_HOME` (`helm/charts/storefront/tests/test_render.py`,
`helm/charts/bare-metal-storefront/tests/test_render.py`, `helm/tests/test_release_topology.py`,
`scripts/tests/test_bare_metal_compose.py`, `scripts/tests/test_lane_compose.py`). Nothing holds
the source, which is the half that drifted when the bare-metal storefront came to read some
twenty-six settings from its environment.

The signing credential is no longer an environment read: since `administer-a-storefront-as-an-operator`
(its D10) every signing service reads it from the file its configuration names, and
`market_identity.credential_file.refuse_retired_credential_variable`, in `kit/identity`, refuses
the retired `ARKHAI_IDENTITY_CREDENTIAL`. The wallet key travels in the storefront's secret
overlay, as `deployment-state`'s "A storefront's secrets reach it through its secret overlay"
requires.

The environment reads in the projects this design scans, at the design's commit, other than the
resolver variables:

| Project | File | Read | Kind |
|---|---|---|---|
| `domains/vms/storefront` | `market_storefront/utils/logging_config.py` | `K_SERVICE`, `K_REVISION` | platform metadata selecting stdout logging on Cloud Run |
| `domains/vms/storefront` | `market_storefront/cli_common.py` | `os.environ.copy()` in `run_step` | the environment handed to the `network` group's subprocesses |
| `domains/vms/storefront` | `market_storefront/groups/config.py` | `environ=os.environ` | handed to the settlement migration, whose diagnostics name legacy variables still set |
| `provisioning/compute/service` | `compute_provisioning_service/app_runtime.py` | `os.environ` taken as a default, `ANSIBLE_CONFIG` written into it | the environment handed to `ansible-playbook` |
| `provisioning/compute/ansible` | `compute_provisioning_ansible/runner.py`, `host_keys.py` | `dict(os.environ)`, `{**os.environ, "LC_ALL": "C"}` | the environment handed to a subprocess |
| `provisioning/compute/ansible` | `compute_provisioning_ansible/callback_plugins/arkhai_failure_records.py` | `ARKHAI_FAILURE_RECORDS_PATH` | read inside `ansible-playbook`, which the runner names it for |
| `domains/apicredits/service` | `apicredits_service/config.py` | `STOREFRONT_TOML_PATH` | an application setting: a path to another service's file holding an admin key |

The deployment definitions of the services in scope set these beyond their resolver variables:
`compose/seller.yml`'s `seller-provisioning` sets eight `PROVISIONING_*` settings, six of them
interpolated from the operator's shell; `domains/apicredits/compose.yml` and
`compose.apicredits-lane.yml` set the API-credit service's admin-key and signing-credential paths,
its trusted principals and, in the lane, its injected time; and the images bake `PORT` (VM and
API-credit storefronts), `MODEL_VERSION` (VM storefront), `APICREDITS_PORT` and
`APICREDITS_DATABASE_URL` (API-credit service), and `ANSIBLE_ROLES_PATH` and
`ANSIBLE_COLLECTIONS_PATH` (provisioning service).

One gap the source cannot show: the shared payments model and `[[DisputeCredential]]` accept
`api_key_env`, the buyer's form, which `kit/arkhai-payments` and `kit/deal-lifecycle` resolve from
the process environment for any role. A storefront's values schemas refuse it in a chart's public
`config`, but nothing holds the rest of a storefront's committed configuration to the rule that a
storefront's secret never reaches it through a variable its configuration names.

## Goals / Non-Goals

**Goals:**

- A mechanical check that every service in scope reads its environment only for its resolver
  variables and for reads of a closed set of kinds, each declared beside its package with a
  reason.
- Every deployment definition of those services — Compose stacks and images, beside the charts
  already held — sets only their resolver variables, held by static configuration tests, and
  conforms when this change lands.
- No committed storefront configuration names a variable holding a storefront's secret.

**Non-Goals:**

- A runtime refusal of any kind: a service never refuses to start because a value reached it
  through its environment, and the loaders' override layer stays an operator's last resort.
- The registry, whose legacy loader is exempt until it moves onto the shared configuration loader.
- The buyer CLIs, the API-credit middleware and sample application, the lane doubles, the e2e
  harness, tooling, and the shared kits: the rule binds the services.
- Moving the API-credit storefront onto profiles: it loads as the VM and bare-metal storefronts do.

## Decisions

### D1 — The check holds source; static configuration tests hold the definitions

A new tree-only check scans the services' source. Their deployment definitions stay held by
static configuration tests that read them as their tool does: the chart render tests as they
stand, and the Compose and image tests D14 extends. `service-configuration.md` names the check and
those tests together as the rule's enforcement.

Rejected: a source check alone, which left the API-credit Compose stacks and every image unheld;
one check rendering charts and Compose and parsing images itself, which duplicates the render
tests, needs Helm and Docker Compose and so cannot run as a tree-only check; and doing nothing,
which is how the bare-metal drift happened.

### D2 — The check covers every service composition root but the registry

The check scans each service's composition root and the packages only that service composes:

| Service | Projects |
|---|---|
| Storefronts | `domains/vms/storefront`, `domains/bare_metal/storefront`, `domains/apicredits/storefront`, `core/storefront`, `kit/storefront` |
| Provisioning service | `provisioning/compute/service`, `provisioning/compute/ansible`, `domains/vms/provisioning/adapter`, `domains/bare_metal/provisioning/adapter` |
| API-credit service | `domains/apicredits/service` |

The registry (`core/registry`) is exempt until it moves onto the provisioning service's
configuration system: it reads profile-shaped env files through a legacy loader of its own, which
the change index's unowned row "The registry departs from the profile-based configuration" records.
The exemption sits in the check's scope list with that reason, and the check fails if the
registry's project no longer exists, so the exemption cannot outlive it.

Shared kits are outside the scope: a kit's read cannot tell which caller it serves, so a
declaration there would speak for buyers and services alike, and the one real gap a kit carries
for storefronts is held by D5. The scope is a list of project paths in the script, so widening it
is a line and its declarations.

Decided by the owner over a recommendation of the storefront packages alone, to check the
configuration rule across the services; and the registry's exemption is the owner's, over a
recommendation to scan it with a declaration for its loader.

Rejected: the storefront packages alone; the storefronts with every package they compose, whose
kit reads cannot be told apart by caller; and every production package, whose buyers, tooling and
test fixtures the rule does not bind.

### D3 — What counts as a read

A read is any use of the process environment, by any import form — `import os`, `import os as
_os`, `from os import environ, getenv`, and their aliases — with names resolved from the module's
imports, as `scripts/check_time_reads.py` resolves them; a local rebinding of an imported name is
not followed. A use is: `os.environ` subscripted, called through a method, tested with `in`,
iterated, copied, unpacked, wrapped, or passed or assigned as a value, a parameter defaulting to
it included; and `os.environb`, `os.getenv`, `os.getenvb`, `os.putenv` and `os.unsetenv`. A use
naming a literal variable is a named read; every other use is a whole-environment read.

Admitted by name, needing no declaration: `XDG_CONFIG_HOME` in a storefront project, and
`CONFIG_DIRECTORY` and `ACTIVE_PROFILES` in a profile-loaded service, which are the variables
that select which configuration loads. A loader's own override layer is not a read in source,
and a subprocess started without `env=` reads nothing. Tests are outside the scan.

Rejected: counting only calls, which misses `environ=os.environ` and `{**os.environ}`.

### D4 — An allowed read is declared in its package, by file, with a closed kind

A read outside the resolver variables is declared in its package's `pyproject.toml`, keyed by
the file under `src/`, following `[tool.arkhai.architecture.runtime-dependencies]`:

```toml
[tool.arkhai.environment-reads."market_storefront/utils/logging_config.py"]
kind = "platform"
names = ["K_SERVICE", "K_REVISION"]
reason = "Selects stdout logging on Cloud Run, which sets both variables itself."

[tool.arkhai.environment-reads."market_storefront/cli_common.py"]
kind = "subprocess"
whole = true
reason = "run_step passes the operator's environment to the network setup commands it launches, with the virtual environment's PATH added."
```

`kind` is one of three: `platform`, a fact the platform sets about where the process runs;
`subprocess`, an environment handed to a subprocess or read inside one from its parent; and
`migration-diagnostic`, a configuration migration naming legacy variables still set. A named read
passes when its file's entry lists the name; any other read passes when the entry has `whole =
true`. An entry, a name, or a `whole` that matches no read fails, so declarations cannot outlive
the code, as a stale runtime-dependency reason fails.

Rejected: keying by function, more precise only for whole-environment reads, each of which sits
alone in its file, and broken by every rename; one central rules file, away from the code and
mixing permanent allowances with `ARCHITECTURE.toml`'s owned and dated divergences; an allowlist in
the script, invisible from the package; and an open vocabulary of kinds, which the owner's rule —
a service reads its environment only as the VM storefront is allowed to, beside its resolver
variables — closes.

### D5 — A storefront's secret named by a variable is held by a static test

A static test over committed configuration fails when a committed storefront configuration
states `api_key_env` under `[Settlement.arkhai_payments]` or in a `[[DisputeCredential]]` entry:
the storefront charts' values and production examples, the umbrella's values, the Compose stacks'
storefront files, `dev-env/`, the lanes' storefront configurations and every `.example`. Buyer
configuration is outside it, the e2e buyer's `api_key_env` among it. It is of a kind with
`scripts/tests/test_committed_time_sources.py`. The seller-role payments preflight's blocker stops
offering `api_key_env` as a remedy and names only `api_key` in the secret overlay, and the VM
storefront's values-schema docstring stops saying its chart sets the signing credential as a
variable.

`api_key_env` is not the override layer: it is a setting naming another variable, which the kit
reads itself, while an operator's last-resort override is the loader's own prefixed variable, such
as `STOREFRONT_SETTLEMENT__ARKHAI_PAYMENTS__API_KEY`, which stays available.

Decided by the owner over a recommendation of a seller-role readiness blocker in the payments and
dispute kits, after the `attach_agreement` precedent: the rule is held by repository compliance
tests, never by a live check in a service.

Rejected: any refusal in a running service, readiness blocker or startup refusal; a change or
unowned row of its own, which would leave the rule's enforcement knowingly incomplete; leaving the
values schema the only guard; and amending the rule to admit the form.

### D6 — The check runs from `check-packaging` and in its own CI job

`scripts/check_environment_reads.py`, behind `make check-environment-reads`, runs from `make
check-packaging`, as `check-time-reads` does, and in a CI job of its own in `tests.yml`, `check ·
environment reads`, beside `architecture` and `diagrams`, since `check-packaging` does not run in
CI. It reads only the tree. The static configuration tests run in the scripts suite, where CI
already runs it.

Rejected: a rule inside `check-architecture`, which mixes rules files and hides the check under
the architecture job's name.

### D7 — An image sets only its resolver variables

Each image in scope sets, in its runtime stage, only its resolver variables and `PATH`; builder
stages' `UV_*` settings are tooling and stay.

| Image | Variable | Becomes |
|---|---|---|
| API-credit storefront | `PORT`, which nothing reads | removed; its `ARG` still feeds `EXPOSE` |
| VM storefront | `PORT` and `MODEL_VERSION`, which nothing reads | removed |
| API-credit service | `APICREDITS_PORT`, which nothing reads | removed |
| API-credit service | `APICREDITS_DATABASE_URL` | `database_url` in the stack's profile (D12) |
| Provisioning service | `ANSIBLE_ROLES_PATH`, `ANSIBLE_COLLECTIONS_PATH` | settings in the image's `config-docker.yml`, which the service writes into its environment at startup beside `ANSIBLE_CONFIG` |
| Provisioning service | `ACTIVE_PROFILES="docker"` | stays: a resolver variable |

The Ansible paths follow
[`configuration.md`, "Application settings stay out of the environment"](../../../docs/guidance/engineering/configuration.md#application-settings-stay-out-of-the-environment):
a variable a subprocess reads itself is a setting the service writes into its environment once.
No released form changes meaning: the removed variables have no reader, and the moved values keep
their values.

### D8 — The rule's check is a requirement of `deployment-state`

`deployment-state` gains "A service's environment reads are checked in its source and
definitions", stating the scope, the resolver variables, the three kinds, the declaration beside
the package, the registry's exemption, the definitions' tests, and that the check is never a
runtime refusal. "A storefront's configuration reaches it through its configuration system" names
that requirement as its enforcement, and "A storefront's secrets reach it through its secret
overlay" gains the committed-configuration scenario of D5.

### D9 — Implementation cadence

One round, implemented in one session: the check, its declarations, target and CI job; the
definition tests; the image, Compose and profile changes; the API-credit service's fallback
removal; the wording fixes; and the documentation and specification, before closeout.

Decided by the owner over a recommendation of two rounds, the source check before the
definitions.

### D10 — The seller stack's provisioning principals live in a copy of a committed example

`compose/seller.yml`'s provisioning service sets only `CONFIG_DIRECTORY=/app/config` and
`ACTIVE_PROFILES=seller,operator`, and mounts the packaged `config.yml` and `config-seller.yml`
and the operator profile into that directory, as `compose.vms-local.yml` mounts its profiles:

```yaml
  seller-provisioning:
    environment:
      - CONFIG_DIRECTORY=/app/config
      - ACTIVE_PROFILES=seller,operator
    volumes:
      - ../provisioning/compute/service/src/compute_provisioning_service/config/config.yml:/app/config/config.yml:ro
      - ../provisioning/compute/service/src/compute_provisioning_service/config/config-seller.yml:/app/config/config-seller.yml:ro
      - ./seller-provisioning.yml:/app/config/config-operator.yml:ro
```

The operator profile is a gitignored `compose/seller-provisioning.yml`, copied from the committed
`compose/seller-provisioning.yml.example`, which holds well-known development principals for the
provisioning authority, the storefront it serves and its administrator — those of committed
development credentials where the repository holds them — marked never for a public network:

```yaml
identity:
  scheme: eip191
  identifier: "0x…"
storefront_identity:
  scheme: eip191
  identifier: "0x…"
admin_identity:
  scheme: ed25519
  identifier: "…"
```

A make target only copies the example, leaving an existing copy untouched and printing no value,
as [`configuration.md`, "A stack's configuration lives in committed files"](../../../docs/guidance/engineering/configuration.md#a-stacks-configuration-lives-in-committed-files)
gives it, and the stack refuses a missing copy, naming the target. `PROVISIONING_STOREFRONT_SITE_ID`
goes, since `config-seller.yml` already states `storefront_site_id`, and `host_definitions_path`
joins `config-seller.yml` at the path the stack mounts the host document. The seller quickstart's
"Bring it up" replaces the six identity variables with running the target and replacing each
principal with the seller's own, and the indexer quickstart follows it. YAML also ends the quoting
an `0x`-prefixed identifier needs as a variable.

Decided by the owner, over a recommendation of an operator profile mounted by a path variable:
well-known development identities are committed for the stack's test use, in an example a make
target copies, and a seller following the quickstart replaces them.

Rejected: folding the principals into the storefront's `config.seller.toml`, a cross-service read
of the kind D13 removes; a make target writing the profile from shell variables, which carries
held values in the tooling; and an `env_file` of `PROVISIONING_*` lines, which are still container
variables.

### D11 — The services' definitions conform in this change

The deployment definitions of every service in scope conform when this change lands, and their
tests hold them: the API-credit storefront and service comply, the service's image and Compose
stacks brought onto its profiles (D7, D12), and the seller stack's eight `PROVISIONING_*`
variables leave its environment (D10). `ACTIVE_PROFILES` is the expected environment variable of a
profile-loaded service. The buyer CLIs are outside the rule. The API-credit storefront keeps
loading as the VM and bare-metal storefronts do.

Decided by the owner over a recommendation to hold only the definitions that already comply and
record the rest as unowned work.

### D12 — The API-credit service's stacks configure it through profiles

`credits-service` sets only `CONFIG_DIRECTORY=/app/config` and `ACTIVE_PROFILES`. A committed
`dev-env/apicredits/config-stack.yml` states `storefront_admin_key_file` and
`site_signing_key_file` at the paths the stack mounts, the `seller` and `service`
`trusted_principals`, and `database_url`; a lane-only `config-lane-time.yml` states `time.source:
injected` and adds only the `admin` principal, which Dynaconf's dict merge adds as a key without
repeating the base lists, as `dev-env/provisioning/config-lane-time.yml` keeps the provisioning
service's injected time lane-only. `test_committed_time_sources.py` keeps holding injected time to
the lanes.

Rejected: keeping the principals in the environment because committed lists merge, which a
profile stating only the added role avoids.

### D13 — The API-credit service stops reading the storefront's file

`_resolve_storefront_admin_key_from_mount`, which read an `admin_api_key` from the storefront's
`storefront.toml` at `STOREFRONT_TOML_PATH` or `/etc/arkhai/storefront.toml`, is removed:
`storefront_admin_key` and `storefront_admin_key_file` are the service's only forms. No committed
stack uses the fallback. A deployment relying on it holds no fallback admin key after the upgrade;
before 1.0.0 that takes the service's minor bump and no compatibility path
([`package-versions.md`, "Before 1.0.0"](../../../docs/guidance/repository/package-versions.md#before-100)).
Nothing refuses the variable: a path the service stopped reading is not refused.

### D14 — Static configuration tests hold the definitions

Beside the chart render tests as they stand: every Compose service of the services in scope, in
every committed stack, holds only its resolver variables — `XDG_CONFIG_HOME` for a storefront,
`CONFIG_DIRECTORY` and `ACTIVE_PROFILES` for a profile-loaded service, and the lanes' interpreter
variable `PYTHONPATH` — folding in the bare-metal and lane assertions; every image of those
services sets only what D7 admits; and D5's test holds committed storefront configuration. The
registry's stacks and image are outside all three.

### D15 — Names

The change keeps its name, since renaming a change in flight moves its records; its proposal
describes the services' scope. The check is `scripts/check_environment_reads.py`, behind `make
check-environment-reads`, and its table is `[tool.arkhai.environment-reads]`.

## Implementation cadence

One round of one session (D9).

## Risks / Trade-offs

- [The check holds only what the repository commits] → An operator's own file can still state
  `api_key_env` or a container variable; judging conformance in the repository is the rule's
  choice, and the override layer stays theirs.
- [A seller upgrading the seller stack must write the operator profile] → The stack refuses a
  missing copy naming the target, and the quickstart gives the step.
- [A deployment relying on the API-credit service's storefront-file fallback loses its admin key]
  → No committed stack uses it; the minor bump and the release notes name it.

## Open Questions

None.
