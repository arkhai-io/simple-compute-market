# Design — check service environment reads

## Context

Opened 2026-10-15 from design review 02 of `share-site-projection-state` (finding §8.1), which
asked for its open question about such a check to be settled; the owner gave the check a change
of its own. That change, archived 2026-10-19, states the rule this one checks:
`deployment-state`'s "A storefront's configuration reaches it through its configuration system",
the storefront form of
[`configuration.md`, "The configuration system carries every value"](../../../../docs/guidance/engineering/configuration.md#the-configuration-system-carries-every-value).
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
| `domains/vms/negotiation` | `arkhai_vms_negotiation/rl/arkhai_common.py` | `ARKHAI_NODE_TYPES`, `ARKHAI_GPU_SLOT_MAP`, `ARKHAI_JOB_GPU_NODES`, `ARKHAI_JOB_GPU_<n>_NODES`, and the model-path variable its caller names, `ARKHAI_NEGOTIATOR_SELLER_MODEL_PATH` or `ARKHAI_NEGOTIATOR_BUYER_MODEL_PATH` | application settings of the RL policy: the node-type count and checkpoint, read on the seller's path when a configured policy names `rl`, and a slot map and job node counts nothing uses (D16) |
| `provisioning/compute/service` | `compute_provisioning_service/config.py` | `_load_bootstrap(os.environ)` at module level | the loader's own bootstrap, which takes only `CONFIG_DIRECTORY` and `ACTIVE_PROFILES` from the mapping (D3) |
| `provisioning/compute/service` | `compute_provisioning_service/app_runtime.py` | `os.environ` taken as a default, `ANSIBLE_CONFIG` written into it | the environment handed to `ansible-playbook` |
| `provisioning/compute/ansible` | `compute_provisioning_ansible/runner.py`, `host_keys.py` | `dict(os.environ)`, `{**os.environ, "LC_ALL": "C"}` | the environment handed to a subprocess |
| `provisioning/compute/ansible` | `compute_provisioning_ansible/callback_plugins/arkhai_failure_records.py` | `ARKHAI_FAILURE_RECORDS_PATH` | read inside `ansible-playbook`, which the runner names it for |
| `domains/apicredits/service` | `apicredits_service/config.py` | `STOREFRONT_TOML_PATH` | an application setting: a path to another service's file holding an admin key |

The deployment definitions of the services in scope set these beyond their resolver variables:
`<root>/compose/seller.yml`'s `seller-provisioning` sets eight `PROVISIONING_*` settings, six of them
interpolated from the operator's shell; `domains/vms/compose.yml` sets `PYTHONPATH=/app:/app/src` on
both VM storefronts, which the image, holding only the installed wheels, does not need;
`domains/apicredits/compose.yml` and `compose.apicredits-lane.yml` set the API-credit service's
admin-key and signing-credential paths, its trusted principals and, in the lane, its injected time;
and the images bake `PORT` (VM and API-credit storefronts), `UV_HTTP_RETRIES` (API-credit
storefront), `MODEL_VERSION` (VM storefront), `APICREDITS_PORT` and `APICREDITS_DATABASE_URL`
(API-credit service), and `ANSIBLE_ROLES_PATH` and `ANSIBLE_COLLECTIONS_PATH` (provisioning
service).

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
  already held — sets only their resolver variables, and an image its `PATH`, held by static
  configuration tests, and conforms when this change lands.
- No committed storefront configuration names a variable holding a storefront's secret.
- The repository ships only the Compose stacks its end-to-end lanes run, and an operator deploys
  through the charts, which the seller, bare-metal seller and indexer quickstarts walk through
  (D10).

**Non-Goals:**

- A runtime refusal of any kind: a service never refuses to start because a value reached it
  through its environment, and the loaders' override layer stays an operator's last resort.
- The registry, whose legacy loader is exempt until it moves onto the shared configuration loader.
- The buyer CLIs, the API-credit middleware and sample application, the lane doubles, the e2e
  harness, tooling, and the shared kits: the rule binds the services.
- Repairing the issue-discovery harness beyond the stack it names (D10): its missing working
  directories are `restore-issue-discovery-thin-runner`'s.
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
| Storefronts | `domains/vms/storefront`, `domains/vms/negotiation`, `domains/bare_metal/storefront`, `domains/apicredits/storefront`, `core/storefront`, `kit/storefront` |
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

`domains/vms/negotiation` is in the storefronts' scope although the VM buyer composes it too: its
RL policy reads application settings on the seller's request path, so leaving it out would leave
the storefront rule unenforced where it is broken today. Once those settings are a parameter its
callers pass (D16), the package reads nothing but `XDG_CONFIG_HOME`, its storefront's resolver
variable, so the rule binds the buyer's use of it in nothing.

Decided by the owner over a recommendation of the storefront packages alone, to check the
configuration rule across the services; and the registry's exemption is the owner's, over a
recommendation to scan it with a declaration for its loader. The VM negotiation package joined the
scope in the triage of design review 13 (F1), on the triage's recommendation, over keeping
packages shared with a buyer out of the scan and recording its reads as an unowned row.

Rejected: the storefront packages alone; the storefronts with every package they compose, whose
kit reads cannot be told apart by caller; every production package, whose buyers, tooling and
test fixtures the rule does not bind; and leaving out packages a service shares with a buyer,
which left the RL policy's reads on the seller's path unchecked.

### D3 — What counts as a read

A read is any use of the process environment, by any import form — `import os`, `import os as
_os`, `from os import environ, getenv`, and their aliases — with names resolved from the module's
imports, as `scripts/check_time_reads.py` resolves them; a local rebinding of an imported name is
not followed. A use is: `os.environ` subscripted, called through a method, tested with `in`,
iterated, copied, unpacked, wrapped, or passed or assigned as a value, a parameter defaulting to
it included; `os.environb`, `os.getenv`, `os.getenvb`, `os.putenv` and `os.unsetenv`; and
`os.path.expandvars`, which reads whatever variable its text names. A use naming a literal
variable is a named read; every other use is a whole-environment read, an expansion among them.
A library function that reads variables of its own fixed choice, such as `os.path.expanduser` or
`tempfile.gettempdir`, is not a read: no setting of the service's can reach it that way.

Admitted by name, needing no declaration: `XDG_CONFIG_HOME` in a storefront project, and
`CONFIG_DIRECTORY` and `ACTIVE_PROFILES` in a profile-loaded service, which are the variables
that select which configuration loads. A loader's own override layer is not a read in source,
and a subprocess started without `env=` reads nothing. Tests are outside the scan.

A service's loader therefore names the resolver variables where it reads them. The provisioning
service's `_load_bootstrap` takes the environment as a mapping today, which is a whole-environment
read; it takes `config_directory` and `active_profiles` instead, and `config.py` passes
`os.environ.get("CONFIG_DIRECTORY")` and `os.environ.get("ACTIVE_PROFILES", "")`. An absent and an
empty value mean what they mean today, and the function stays the seam its tests give controlled
values through. The e2e harness's own copy of the seam is outside the scope and unchanged.

The loader's reads were settled in the triage of design review 26 (F2), on the triage's
recommendation. `os.path.expandvars` joined the list in the triage of implementation review 36
(F1), which found the Ansible runner's two expansions of a configured path passing undeclared.

Rejected: counting only calls, which misses `environ=os.environ` and `{**os.environ}`; following a
mapping into the function it is passed to and proving which names it reads there, which adds
data-flow analysis to a syntax scan for one call; and a fourth kind of declaration for a loader's
bootstrap, under which any setting later read from that mapping would pass.

### D4 — An allowed read is declared in its package, by file, with a closed kind

A read outside the resolver variables is declared in its package's `pyproject.toml`, keyed by
the file under `src/`, following `[tool.arkhai.architecture.runtime-dependencies]`; a
whole-environment read is declared by the function it sits in:

```toml
[tool.arkhai.environment-reads."market_storefront/utils/logging_config.py"]
kind = "platform"
names = ["K_SERVICE", "K_REVISION"]
reason = "Selects stdout logging on Cloud Run, which sets both variables itself."

[tool.arkhai.environment-reads."market_storefront/cli_common.py"]
kind = "subprocess"
whole = ["run_step"]
reason = "run_step passes the operator's environment to the network setup commands it launches, with the virtual environment's PATH added."
```

`kind` is one of three: `platform`, a fact the platform sets about where the process runs;
`subprocess`, an environment handed to a subprocess or read inside one from its parent; and
`migration-diagnostic`, a configuration migration naming legacy variables still set. A named read
passes when its file's entry lists the name. A whole-environment read passes when the entry's
`whole` lists the function enclosing it, its innermost `def` by name, or `"<module>"` for a use
at module level; a whole-environment use in a function the entry does not list fails, so a second
use added to a declared file needs its own reason. An entry, a name, or a function in `whole` that
matches no read fails, so declarations cannot outlive the code, as a stale runtime-dependency
reason fails, and a renamed function fails until its entry follows it.

Revised in the triage of design review 13 (F4), on the triage's recommendation, over `whole =
true` for the file: each whole-environment read sits alone in its file today, but a boolean would
admit any later one in the same file, the drift the check exists to catch.

Rejected: `whole = true` for the file, for that reason; a count of whole-environment uses, which
says nothing of which use is the reasoned one, so a use added in place of a removed one passes; a
marker comment per use, more machinery than a function name; keying named reads by function too,
since a second read of a declared name serves its declared purpose; one central rules file, away from the code and
mixing permanent allowances with `ARCHITECTURE.toml`'s owned and dated divergences; an allowlist in
the script, invisible from the package; and an open vocabulary of kinds, which the owner's rule —
a service reads its environment only as the VM storefront is allowed to, beside its resolver
variables — closes.

### D5 — A storefront's secret named by a variable is held by a static test

A static test over committed configuration fails when a committed storefront configuration
states `api_key_env` under `[Settlement.arkhai_payments]` or in a `[[DisputeCredential]]` entry:
the storefront charts' values and production examples, the umbrella's values, the Compose stacks'
storefront files, `dev-env/`, the lanes' storefront configurations and every `.example`. Buyer
configuration is outside it, the e2e buyer's `api_key_env` among it. Those files are found by
their paths; beside them the test reads every file a rendered Compose stack mounts into a
storefront's `/etc/arkhai/`, so one whose name no path pattern foresees is held too (the triage of
implementation review 36, F3). It is of a kind with
`scripts/tests/test_committed_time_sources.py`. The seller-role payments preflight's blocker stops
offering `api_key_env` as a remedy and names only `api_key` in the secret overlay, and the VM
storefront's values-schema docstring stops saying its chart sets the signing credential as a
variable.

`api_key_env` is not the override layer: it is a setting naming another variable, which the kit
reads itself, while an operator's last-resort override is the loader's own prefixed variable, such
as `STOREFRONT_SETTLEMENT__ARKHAI_PAYMENTS__API_KEY`, which stays available.

A buyer runs the same payments preflight, so its blocker names each role its own form: `api_key`
in the overlay for a seller, `api_key_env` for a buyer. The access check's message names both.

Decided by the owner over a recommendation of a seller-role readiness blocker in the payments and
dispute kits, after the `attach_agreement` precedent: the rule is held by repository compliance
tests, never by a live check in a service.

Rejected: any refusal in a running service, readiness blocker or startup refusal; a change or
unowned row of its own, which would leave the rule's enforcement knowingly incomplete; leaving the
values schema the only guard; and amending the rule to admit the form.

### D6 — The check runs from `check-packaging` and in its own CI job

`check_environment_reads.py`, in `scripts/` and behind `make check-environment-reads`, runs from `make
check-packaging`, as `check-time-reads` does, and in a CI job of its own in `tests.yml`, `check ·
environment reads`, beside `architecture` and `diagrams`, since `check-packaging` does not run in
CI. It reads only the tree. The static configuration tests run in the scripts suite, where CI
already runs it.

Rejected: a rule inside `check-architecture`, which mixes rules files and hides the check under
the architecture job's name.

### D7 — An image sets only its resolver variables

Each image in scope sets, in its Dockerfile's runtime stage, only its resolver variables and
`PATH`, which says where the container's programs are and configures nothing in the service. What a
base image sets is not the Dockerfile's, and builder stages' `UV_*` settings are tooling and stay.

| Image | Variable | Becomes |
|---|---|---|
| API-credit storefront | `PORT`, which nothing reads | removed; its `ARG` still feeds `EXPOSE` |
| API-credit storefront | `UV_HTTP_RETRIES`, a setting of `uv`, which the runtime stage never runs | removed |
| VM storefront | `PORT` and `MODEL_VERSION`, which nothing reads | removed |
| API-credit service | `APICREDITS_PORT`, which nothing reads | removed |
| API-credit service | `APICREDITS_DATABASE_URL` | `database_url` in the stack's profile (D12) |
| Provisioning service | `ANSIBLE_ROLES_PATH` | `ansible_roles_path` in the packaged `settings.toml`, defaulting to the image's `/opt/provisioning/compute/iac/ansible/roles` as `vm_playbook_path` defaults to its playbook, any profile overriding it; the service writes it into its environment at startup beside `ANSIBLE_CONFIG` |
| Provisioning service | `ANSIBLE_COLLECTIONS_PATH` | removed: its value is Ansible's own default for the image's `appuser`, `~/.ansible/collections:/usr/share/ansible/collections` (confirmed in planning, below) |
| Provisioning service | `ACTIVE_PROFILES="docker"` | stays: a resolver variable |

The Ansible paths follow
[`configuration.md`, "Application settings stay out of the environment"](../../../../docs/guidance/engineering/configuration.md#application-settings-stay-out-of-the-environment):
a variable a subprocess reads itself is a setting the service writes into its environment once.
The roles path's default sits in the packaged defaults rather than the image's `docker` profile
because the chart replaces that profile with `production,provisioning-secrets`, which states no
Ansible path; a default every profile inherits keeps the value under the image's profile, the
chart's and the stacks' alike. A unit test holds that startup under the production profile's
settings exports it, and `test_relay_assets.py` holds the setting where it holds the Dockerfile
line today. No released form changes meaning: the removed variables have no reader or equal
Ansible's own default, and the moved value keeps its value under every profile.

Planning confirmed the collections path from the image's definition: the runtime stage pins
ansible-core `>=2.17,<2.20`, whose default `COLLECTIONS_PATHS` is `{{ ANSIBLE_HOME ~
"/collections:/usr/share/ansible/collections" }}` with `ANSIBLE_HOME` `~/.ansible`; the stage
creates `appuser` with `useradd --create-home` and runs as `USER appuser`, so `~` is that user's
home, and the provisioning chart sets no `runAsUser` or `HOME` that would move it. The
baked value is that default, so the variable is removed rather than made a setting. The
implementation confirms it in the built image, `ansible-config dump` showing the same
`COLLECTIONS_PATHS` without the variable; were it to differ, the variable becomes a setting as
`ansible_roles_path` is, which this decision already gives as the alternative.

The built image confirmed it. `ansible-config dump --only-changed` lists no setting, and the dump
gives `COLLECTIONS_PATHS(default) = ['/home/appuser/.ansible/collections',
'/usr/share/ansible/collections']`, where `ansible-galaxy collection list` finds the four
collections. After the service's startup step the roles path is
`DEFAULT_ROLES_PATH(env: ANSIBLE_ROLES_PATH)`, the four shared roles' directory.

The two variables differ in what they do to an `ansible.cfg` an operator names in `ansible_cfg`.
The baked collections variable won over such a file, which Ansible's default does not: a file
stating `home` or `collections_path` now decides that path, and the operator handbook says what it
must keep. The roles path the service writes still wins over the file's `roles_path`, as the image's
did, and does so outside the image too, so a service run natively from a checkout states its own;
an empty `ansible_roles_path` exports nothing.

The lanes run provisioning mocked, so no playbook runs there and they are no evidence for the roles
path. The native Ansible gate is: it runs inside the image, and its pass over the shared
configuration runs under what the service's startup exports.

Revised in the triage of design review 13 (F2), on the triage's recommendation, over the paths in
`config-docker.yml`, which the chart's profiles never load. The triage of design review 26 (F5)
added `UV_HTTP_RETRIES` and stated the `PATH` allowance in the requirement's body, which had left
it to a scenario.

Rejected: refusing `PATH` too, under which every image would start its programs by full path, as
would anyone running a command in a container.

### D8 — The rule's check is a requirement of `deployment-state`

`deployment-state` gains "A service's environment reads are checked in its source and
definitions", stating the scope, the resolver variables, the three kinds, the declaration beside
the package, the registry's exemption, the definitions' tests, and that the check is never a
runtime refusal. "A storefront's configuration reaches it through its configuration system" names
that requirement as its enforcement, "A storefront's secrets reach it through its secret
overlay" gains the committed-configuration scenario of D5, and "A stack's configuration lives in
committed files" binds the lanes' stacks alone, the full local stack retired (D10).

### D9 — Implementation cadence

One round, implemented in one session: the check, its declarations, target and CI job; the
negotiation package's RL settings (D16); the definition tests; the image, Compose and profile
changes; the API-credit service's fallback removal; the wording fixes; the retirement of the
operator Compose stacks and the quickstarts' move onto the charts (D10), in sections of their own
after the check; and the documentation and specification, before closeout.

Decided by the owner over a recommendation of two rounds, the source check before the
definitions; it stood in the triage of design review 13 when the stacks' retirement joined the
change.

### D10 — The operator Compose stacks are retired; operators deploy through the charts

The repository keeps only the Compose stacks its end-to-end lanes run, which CI runs because its
runner holds no cluster: `compose.vms.yml`, `compose.vms-local.yml`, `compose.vms-lane.yml`,
`compose.bare-metal.yml`, `compose.bare-metal-local.yml`, `compose.apicredits.yml`,
`compose.apicredits-local.yml`, `compose.apicredits-lane.yml`, `compose.dev.yml`,
`compose.payments-double.yml` and the domain files they include,
`domains/{vms,bare_metal,apicredits}/compose.yml`. Every other stack is deleted: no CI lane runs
one, and each operator stack is maintained beside a chart that does the same work. `<root>/` before a
path marks a file this change deletes, which no citation of it can resolve:

| Removed | What it was |
|---|---|
| `<root>/compose/seller.yml` | the VM seller's stack, its eight `PROVISIONING_*` variables with it |
| `<root>/compose/registry.yml`, `<root>/config.registry.env.example` | the indexer's registry stack and its hand-filled env file |
| `<root>/compose/registry.dev.yml`, `<root>/compose/external.yml` | a development registry overlay and the network it names, used by nothing else |
| `<root>/core/registry/docker-compose.yml` | the registry project's own stack |
| `<root>/docker-compose.yml` | the full local stack, both markets on one chain, whose users move as below |

An operator deploys through the charts: `docs/seller-quickstart.md` walks a VM seller through the
storefront and provisioning charts, its `config.seller.toml` becoming the agent's `config` beside
its Secret overlay and its credential files Secrets; `docs/bare-metal-seller-quickstart.md`
through the bare-metal storefront chart, `compose.bare-metal.yml` staying only as the lane's;
`docs/indexer-quickstart.md` through the registry chart. The operator handbook stops saying the
quickstarts walk through a first setup under Compose and drops its Compose instructions for
operators. Each rewritten quickstart is tried once against a cluster before closeout.

The full local stack's users move onto two files the VM lane already layers, `compose.vms.yml` with
`compose.vms-local.yml`, which run the chain, both VM registries, both VM storefronts and their
provisioning services, on wall time and without the lane's doubles:

| User | Becomes |
|---|---|
| The issue-discovery harness, whose phases, collectors, profiles and workarounds name `-f <root>/docker-compose.yml` | the two files, in its configuration and in the two tests of its suite that assert the arguments |
| The validation runbook's local procedure, `core/registry/README.md`'s quick start and `DEPLOYMENT_AND_CONFIG.md`'s command | the two files; what they say of the API-credit services goes, that market's stack being its lane's |
| The root `make deploy-compose` and `make stop-compose`, a bare `docker compose` | removed; `make -C e2e-tests test-e2e-vm` and its `-down` target run the VM stack, and the change index's unowned row on the deployment targets stops naming `deploy-compose` |
| `test_committed_stack_values.py`, `test_lane_compose.py`, `test_multi_storefront_compose.py` and the e2e unit test `test_domain_stack_configuration.py` | the full stack's cases go; the check that Bob's and Alice's provisioning authorities are isolated renders the two files |

The harness cannot bring its stack up today: the bare file's services refuse to start without
their identities, which only the overlays bind. So the deletion takes nothing from it that works,
and the two files give it the bindings it lacked. It is verified by its own suite, a dry run and a
render of the two files. No strict run is claimed to pass: its configuration also names three
working directories that no longer exist, which `restore-issue-discovery-thin-runner` repairs.

The README's tree, `test_committed_time_sources.py`'s reading of the removed files, the mentions of
the full local stack in `compose-stacks.md`, `dev-env/identities/README.md`, `TESTING.md` and the
retained files' comments, and every citation of the removed files in `DEPLOYMENT_AND_CONFIG.md`,
`buyer-compute-rfqs/configuration.md`, `introduction-custody/configuration.md`,
`deployment-state/architecture.md` and the packaged settings comments follow. "A stack's
configuration lives in committed files" binds the lanes' stacks alone. The registry's exemption (D2)
concerns its loader and is unchanged: its Compose stacks are deleted, not converted.

The provisioning service's packaged `config-seller.yml` was loaded by the deleted seller stack
alone. It stays, its comments saying what deployment it fits, and whether to retire it is an
unowned row of the change index. The root `build-seller-for-host` target goes: it matched the
image's user to the owner of a key that stack bind-mounted. `test_lane_compose.py` renders the two
files as the local run, holding it to no lane profile, lane file, double or injected time.

Trying the quickstarts found two defects in what they deploy. The provisioning chart left service
links on, so a release named `provisioning` crashed on its own Service's `PROVISIONING_PORT`, which
its loader read as a setting; and the storefront chart's production example named no
`storefront_domains`, without which the storefront refuses to start.

Decided by the owner in the triage of design review 13 (F5). The design had taken A′, an operator
profile in a gitignored copy of a committed example a make target copies, holding well-known
development principals; the review found it contradicted "A stack's configuration lives in
committed files", and the triage recommended modifying that requirement to admit the copy. The
owner directed instead that the repository's own checks read only committed files, and, shown that
no CI job runs `<root>/compose/seller.yml` or `<root>/compose/registry.yml` and that the quickstarts alone send
operators to them, that every stack the lanes do not run is removed and operators use the charts.
The full local stack's users were settled in the triage of design review 26 (F1), on the triage's
recommendation: the design had said only the validation runbook brought that stack up.

Rejected: leaving the harness's configuration naming the deleted file until
`restore-issue-discovery-thin-runner` lands; keeping `<root>/docker-compose.yml` for its remaining users,
none of which needs both markets on one chain; the operator copy of a committed example (A′), which
the stack requirement refused; a required Compose interpolation naming the operator's profile, the
stack's other operator files' form, which kept a stack nothing tests conforming for its deletion; a
committed CI overlay binding well-known principals, since no CI job runs the stack; and moving the
quickstarts onto the charts in a change of their own, leaving this change to fix a stack that change
would delete.

### D11 — The services' definitions conform in this change

The deployment definitions of every service in scope conform when this change lands, and their
tests hold them: the API-credit storefront and service comply, the service's image and Compose
stacks brought onto its profiles (D7, D12), the seller stack's eight `PROVISIONING_*` variables
leave with the stack (D10), and the VM Compose storefronts drop `PYTHONPATH`, with the comment
claiming policy discovery needs it. `ACTIVE_PROFILES` is the expected environment variable of a
profile-loaded service. The buyer CLIs are outside the rule. The API-credit storefront keeps
loading as the VM and bare-metal storefronts do.

The lanes' provisioning services took their database, storefront URL and definition documents'
paths from `PROVISIONING_*` variables too, and a `REDIS_URL` nothing reads. The settings are in
their site profiles under `dev-env/provisioning/`, and `REDIS_URL` is gone.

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

`compose.apicredits-local.yml` mounts the profiles, not `domains/apicredits/compose.yml`: they name
the development principals, and a base file binds no deployment's profile. The service skips a
profile file that is absent and, with no credential configured, answers unauthenticated, so the
base file alone would have started an open service. Its command therefore looks for the profile
first and refuses naming it, which keeps the requirement's "A base stack runs without its overlay"
true.

Rejected: keeping the principals in the environment because committed lists merge, which a
profile stating only the added role avoids.

### D13 — The API-credit service stops reading the storefront's file

`_resolve_storefront_admin_key_from_mount`, which read an `admin_api_key` from the storefront's
`storefront.toml` at `STOREFRONT_TOML_PATH` or `/etc/arkhai/storefront.toml`, is removed:
`storefront_admin_key` and `storefront_admin_key_file` are the service's only forms. No committed
stack uses the fallback. A deployment relying on it holds no fallback admin key after the upgrade;
before 1.0.0 that takes the service's minor bump and no compatibility path
([`package-versions.md`, "Before 1.0.0"](../../../../docs/guidance/repository/package-versions.md#before-100)).
Nothing refuses the variable: a path the service stopped reading is not refused.

The two forms, their refusals and what the gate does are the API-credit capability's configuration
reference, `openspec/specs/api-credits/configuration.md`, which holds the admin key alone;
`DEPLOYMENT_AND_CONFIG.md` links it. Settled in the triage of implementation review 36 (F2), over
the sentence section 9 had put in `DEPLOYMENT_AND_CONFIG.md`, where `AGENTS.md` admits no one
capability's keys.

### D14 — Static configuration tests hold the definitions

Beside the chart render tests as they stand: every Compose service of the services in scope, in
every committed stack — the lanes' alone, once D10 lands — holds only its resolver variables,
`XDG_CONFIG_HOME` for a storefront and `CONFIG_DIRECTORY` and `ACTIVE_PROFILES` for a
profile-loaded service, folding in the bare-metal and lane assertions, `test_lane_compose.py`'s
`PYTHONPATH` exception removed; every image of those services sets only what D7 admits; and D5's
test holds committed storefront configuration. The registry's services and image are outside all
three.

The Compose test names every image a stack runs, as held or as outside, and holds every Compose
file Git lists outside `docs/attachments/` to being in a stack it renders, so a new service or file
is not silently unheld.

Revised in the triage of design review 13 (F3), on the triage's recommendation: the design had
admitted the lanes' `PYTHONPATH`, which its goal, its requirement and `configuration.md` refuse
and the VM storefront image does not need. Should a lane fail without it, the exception returns
with its real reason, recorded in D14 and the requirement.

### D15 — Names

The change keeps its name, since renaming a change in flight moves its records; its proposal
describes the services' scope. The check is `check_environment_reads.py` in `scripts/`, behind `make
check-environment-reads`, and its table is `[tool.arkhai.environment-reads]`.

### D16 — The RL policy's settings reach it from its caller's configuration

`arkhai_vms_negotiation.rl` stops reading its settings from the environment. The settings inference
uses — the number of GPU node-type slots, and the seller and buyer checkpoint paths — become one
settings object the RL strategy is built with, defaulting to today's values: five slots and the
committed checkpoints. `parse_gpu_slot_map` and `parse_job_nodes` are removed: nothing calls them,
and the observation leaves what they would describe at zero, so `ARKHAI_GPU_SLOT_MAP`,
`ARKHAI_JOB_GPU_NODES` and `ARKHAI_JOB_GPU_<n>_NODES` have no effect today. The module-level
singleton `torch_arkhai_strategy` registers under `rl` and its escrow-kind names gives way to a
strategy built from the settings its caller passes when it registers the middleware.

The VM storefront takes them from its configuration, in a `[negotiation.rl]` section of
`storefront.toml`, and passes them where `storefront_round.py` registers the middleware today. A
storefront runs the seller's direction alone, so the section holds two keys, read at startup beside
`[negotiation].multiplier_floor_bps`, whether or not a configured policy names `rl`:

| Key | Absent or empty | Refused at startup, naming the key |
|---|---|---|
| `node_types` | five when absent | anything but an integer of 1 or more, an empty value and a boolean included |
| `seller_model_path` | the committed checkpoint | anything but a string, and a relative path |
| any other key in the section | nothing to read | always |

A path naming no file keeps today's behaviour: a logged warning, and the negotiation ends with
`rl_model_unavailable`. So does a count that does not match the checkpoint, whose input size is
fixed by the count it was trained with.

The packaged `settings.toml` and the template `config init-user` writes state
`[negotiation].seller_model_path` and `buyer_model_path` today, as paths in a source checkout, and
no code reads either. Both keys leave both files. `negotiation.seller_model_path` joins
`market_storefront.retired_settings`' renamed settings, so startup, `config set` and the generated
values schema refuse it, naming `negotiation.rl.seller_model_path`: an operator stating it means to
choose a checkpoint, and an ignored key would run the committed one without a word. The refusal is
a compatibility path, with a row in the release handbook's "Compatibility to retire": it retires in
the second release after the one first carrying it, after which the key is ignored.
`negotiation.buyer_model_path` is ignored: a storefront never runs the buyer's direction.

The buyers, which the rule does not bind (D11), pass their own: the VM buyer's registrar, which
`core/buyer`'s negotiation client calls, reads `ARKHAI_NODE_TYPES` and
`ARKHAI_NEGOTIATOR_BUYER_MODEL_PATH` in the buyer's package and parses them as today: a malformed
count is five and one below 1 is 1; an empty path is the committed checkpoint, and a relative one
resolves against the RL package's directory. So a buyer's behaviour does not change.
`domains/vms/training/README.md`'s inference table and the negotiation package's
`rl/policy-making.md` name the storefront's keys and the buyer's variables. `arkhai-vms-negotiation`
and the VM storefront take their minor bumps; a storefront whose operator set the variables loses
them, as no committed stack or chart does.

As built, importing the strategy's module registers nothing and needs no `torch`. A loaded model is
cached by checkpoint path and observation size, since the storefront registers the policy at each
round and the checkpoint is to be read once; a failed load is not remembered, so a checkpoint put
in place later is found without a restart. No default environment installs `torch`, so no gate runs
the policy's inference tests: `make test-rl` does, and what needs no `torch` is held outside them.

Decided by the owner in the triage of design review 13 (F1), on the triage's recommendation.
Revised in the triage of design review 26, on the triage's recommendation: the settings narrowed to
those inference uses (F4), over a slot map and job node counts that changed nothing; and what each
value means, the old key's refusal and the buyer's parsing were stated (F3).

Rejected: filling the observation from the slot map and job node counts, which changes the model's
inputs and needs evidence of its own that the checkpoints still negotiate; deriving the node-type
count from the checkpoint, a neater interface that changes how a model loads; making the existing
`[negotiation].seller_model_path` the working key, under which an operator who copied the old
default would name a path only a source checkout has; ignoring that key; declaring the reads, which
none of D4's kinds admits, being application settings; keeping the package out of the scan with an
unowned row (D2); and moving the buyers' reads onto configuration too, which the rule does not ask.

### D17 — An operator's multi-line steps are make targets

The steps of the seller and indexer quickstarts that were blocks of shell are targets of the root
`Makefile` over one script, `operator_release.py` in `scripts/`:

| Target | Step |
|---|---|
| `seller-keys`, `registry-keys` | Generate the signing keys, and a seller's SSH key, in the operator's directory |
| `seller-secrets`, `registry-secrets` | Create the Secrets the values name from that directory's files |
| `seller-install`, `registry-install` | Install or upgrade the charts from its values files, awaiting each |
| `seller-check-host` | Reach a host from the provisioning pod with its mounted key, under the host's pin, at port 22 unless `HOST_PORT` gives another |
| `registry-mint-key` | Mint an API key with the administrator key of its settings file |

Each refuses and changes nothing without the parameters naming its target
([`operational-commands.md`](../../../../docs/guidance/engineering/operational-commands.md#an-operational-command-changes-nothing-when-run-bare)),
and takes them from make's command line alone, since a shell may export `NAME` or `HOST`. The
cluster's context is the current one unless `HELM_CONTEXT` gives another, as `kubectl` and `helm`
themselves take it, and each command prints the context and namespace it acts on. A key or
Secret that exists is kept, so a step that stopped partway is run again; the install is `helm
upgrade --install`, so an edited values file is applied by the same command. `make test-rl` runs
the RL policy's tests the validation runbook had as a block. A step of one short command, such as
`ssh-copy-id`, stays in the document. The rest of the runbook's blocks are an unowned row in the
change index.

`seller-check-host` checks the endpoint it is given, not the host's registered entry: its success
shows that the pod logs in under that pin, and the quickstart claims no more.

Each check opens an SSH connection of its own. Ansible reuses an open one, so a check under a wrong
pin answered `pong` when one under the right pin had run in the minute before.

Decided by the owner in the triage of the owner's notes 41 (O2), on the triage's recommendation.
`HOST_PORT` joined in the triage of implementation review 52 (F2), on the triage's recommendation:
a connection states its own `ssh_port`, and the check reached port 22 alone.

Rejected: checking the registered host by its ID through the service's connectivity operation,
which would cover the stored endpoint and pins but needs a request signed with the administrator
key, which no operator command here makes, to a service with no public route; the runbook's other
blocks in this change, a developer's procedures it does not otherwise touch; a shell script per
block, which leaves the operator the paths and their quoting; and replacing an existing Secret,
which a mistyped namespace would turn into another deployment's.

### D18 — The provisioning image installs its Ansible collections from committed archives

The image's four collections are committed as archives under
`provisioning/compute/service/collections/`, packed from the last released image, and installed
from there with `--offline`, which checks each against its own manifest. The build had fetched them
from Galaxy, whose outage failed validation 40's image build and would fail any seller's. The
public-content guard, which refuses an archive it cannot read, admits exactly the files
`scripts/reviewed-binaries.toml` lists, each by path and SHA-256, a commit held to the list it
carries; their projects' test keys are an exception declared in `AGENTS.md`.

The packed collections are those of the released 0.5.0 image, byte-identical to 0.4.0's, and pass
`ansible-galaxy collection verify --offline`. The guard splits a patch at newlines alone: it had
split at every character Python calls a line end, which left text after a carriage return or a
Unicode separator unread.

Decided by the owner in the triage of the owner's notes 41 (O3), who directed the vendoring and
accepted the guard's list as the way to admit it. It is outside this change's stated scope and
recorded here because the change's validation needs it.

Rejected: serving the archives from the owner's production registry, which would name a cloud
project here and need a credential that neither public CI nor a seller building the image holds;
unpacking them into the tree, some 3,900 third-party files; admitting any archive under a
directory, which would admit one nobody read; and waiting for Galaxy.

### Defects fixed outside the stated scope

Each was found while implementing or validating this change, small, and fixed in it.

- **A repeated close leaves the listing's row alone.** Validation 58 failed in
  `test_a_close_retried_after_a_later_write_changes_nothing`: a close stamped `updated_at` in whole
  seconds even on a listing already closed, so an exact retry changed the row whenever it fell in a
  later second. `write_listing_update` in `core/storefront` writes nothing for a close that changes
  neither status nor reason and supplies no other column; a seller's close of a listing
  reconciliation closed is still written. A retried close still sends the close to its registries,
  which is how a registry that missed the first receives it.
- **`market_storefront/__init__.py`** put a checkout's root on `sys.path` for `domains.*` imports no
  packaged code makes; the function is removed.
- **Tests.** `test_make_check_citations.py` failed wherever its caller named a change;
  `kit/introduction-custody`'s pause test raced its worker thread; `test_open_counter_with_no_peer`
  and the issue-discovery duplicate search's `--state` assertion stated outcomes the code does not
  have.

`test_pack_chart.py`'s `docker push`, which failed in three full runs and passed on every rerun, is
not diagnosed; it is an unowned row of the change index.

## Implementation cadence

One round of one session (D9).

## Risks / Trade-offs

- [The check holds only what the repository commits] → An operator's own file can still state
  `api_key_env` or a container variable; judging conformance in the repository is the rule's
  choice, and the override layer stays theirs.
- [A seller running `<root>/compose/seller.yml` loses the stack] → The seller quickstart walks the same
  setup through the charts, tried against a cluster before closeout, and the release notes name
  the removal.
- [An operator who set the RL policy's `ARKHAI_*` variables on a storefront loses them] → No
  committed stack or chart sets them; the storefront's `[negotiation.rl]` keys replace the two that
  had an effect, and the release notes name it.
- [A storefront whose configuration states `[negotiation].seller_model_path` refuses to start after
  the upgrade] → The key has no effect today; the refusal names its replacement, a one-line edit.
- [A deployment relying on the API-credit service's storefront-file fallback loses its admin key]
  → No committed stack uses it; the minor bump and the release notes name it.

- [The committed collections do not follow Galaxy's fixes] → `requirements.yml` pins their versions
  already, and the collections' README says how to change one.

## Open Questions

None.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — The check holds source; static configuration tests hold the definitions | [`deployment-state`'s specification](../../../specs/deployment-state/spec.md), "A service's environment reads are checked in its source and definitions"; [`service-configuration.md`, "A service's environment reads are checked"](../../../../docs/guidance/repository/service-configuration.md#a-services-environment-reads-are-checked) |
| D2 — The check covers every service composition root but the registry | the same requirement; [`service-configuration.md`, "A service's environment reads are checked"](../../../../docs/guidance/repository/service-configuration.md#a-services-environment-reads-are-checked); the scope list in `scripts/check_environment_reads.py` |
| D3 — What counts as a read | the docstring of `scripts/check_environment_reads.py`; [`packaging-checks.md`, "Checks"](../../../../docs/guidance/repository/packaging-checks.md#checks) |
| D4 — An allowed read is declared in its package, by file, with a closed kind | the same requirement; [`service-configuration.md`, "A service's environment reads are checked"](../../../../docs/guidance/repository/service-configuration.md#a-services-environment-reads-are-checked); the table's keys, [`packaging-checks.md`, "Checks"](../../../../docs/guidance/repository/packaging-checks.md#checks) |
| D5 — A storefront's secret named by a variable is held by a static test | [`deployment-state`'s specification](../../../specs/deployment-state/spec.md), ["A storefront's secrets reach it through its secret overlay"](../../../specs/deployment-state/spec.md#requirement-a-storefronts-secrets-reach-it-through-its-secret-overlay); [`service-configuration.md`, "A service's environment reads are checked"](../../../../docs/guidance/repository/service-configuration.md#a-services-environment-reads-are-checked) |
| D6 — The check runs from `check-packaging` and in its own CI job | [`packaging-checks.md`, "Checks"](../../../../docs/guidance/repository/packaging-checks.md#checks); the `check-environment-reads` target's comment in the `Makefile` |
| D7 — An image sets only its resolver variables | [`deployment-state`'s specification](../../../specs/deployment-state/spec.md), "A service's environment reads are checked in its source and definitions"; [`service-configuration.md`, "Application settings stay out of the environment"](../../../../docs/guidance/repository/service-configuration.md#application-settings-stay-out-of-the-environment); the roles path, [`physical-provisioning`'s companion](../../../specs/physical-provisioning/architecture.md); an operator's own file, [operator handbook, "Ansible configuration"](../../../../docs/operator-handbook.md#ansible-configuration) |
| D8 — The rule's check is a requirement of `deployment-state` | [`deployment-state`'s specification](../../../specs/deployment-state/spec.md), "A service's environment reads are checked in its source and definitions", ["A storefront's configuration reaches it through its configuration system"](../../../specs/deployment-state/spec.md#requirement-a-storefronts-configuration-reaches-it-through-its-configuration-system), and the requirements of D5 and D10 |
| D9 — Implementation cadence | none: this change's plan |
| D10 — The operator Compose stacks are retired; operators deploy through the charts | [`deployment-state`'s specification](../../../specs/deployment-state/spec.md), ["A stack's configuration lives in committed files"](../../../specs/deployment-state/spec.md#requirement-a-stacks-configuration-lives-in-committed-files), and its companion's ["Independently operated topology"](../../../specs/deployment-state/architecture.md#independently-operated-topology); [`compose-stacks.md`, "A stack's configuration lives in committed files"](../../../../docs/guidance/repository/compose-stacks.md#a-stacks-configuration-lives-in-committed-files); [`DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition"](../../../../docs/development/DEPLOYMENT_AND_CONFIG.md#per-domain-stack-composition); [`VALIDATION_RUNBOOK.md`, "8. Bring Up Local Stack"](../../../../docs/development/VALIDATION_RUNBOOK.md#8-bring-up-local-stack); [the operator handbook](../../../../docs/operator-handbook.md); the [seller](../../../../docs/seller-quickstart.md), [bare-metal seller](../../../../docs/bare-metal-seller-quickstart.md) and [indexer](../../../../docs/indexer-quickstart.md) quickstarts |
| D11 — The services' definitions conform in this change | [`service-configuration.md`, "A service's environment reads are checked"](../../../../docs/guidance/repository/service-configuration.md#a-services-environment-reads-are-checked), that the buyer CLIs are outside the checks; [`compose-stacks.md`, "A stack's configuration lives in committed files"](../../../../docs/guidance/repository/compose-stacks.md#a-stacks-configuration-lives-in-committed-files) |
| D12 — The API-credit service's stacks configure it through profiles | [`DEPLOYMENT_AND_CONFIG.md`, "Profile-based configuration"](../../../../docs/development/DEPLOYMENT_AND_CONFIG.md#profile-based-configuration) |
| D13 — The API-credit service stops reading the storefront's file | [`api-credits`' configuration, "The shared admin key"](../../../specs/api-credits/configuration.md#the-shared-admin-key); the comments of `domains/apicredits/service/src/apicredits_service/settings.toml` |
| D14 — Static configuration tests hold the definitions | [`deployment-state`'s specification](../../../specs/deployment-state/spec.md), "A service's environment reads are checked in its source and definitions"; [`service-configuration.md`, "A service's environment reads are checked"](../../../../docs/guidance/repository/service-configuration.md#a-services-environment-reads-are-checked) |
| D15 — Names | none: the names are the check's own |
| D16 — The RL policy's settings reach it from its caller's configuration | [`domains/vms/training/README.md`](../../../../domains/vms/training/README.md); the VM storefront's packaged `settings.toml` comments; [`docs/configuration.md`](../../../../docs/configuration.md); the old key's refusal, [release handbook, "Compatibility to retire"](../../../../docs/release-handbook.md#compatibility-to-retire); running the tests, [`VALIDATION_RUNBOOK.md`, "5. Optional Environment-Dependent Local Tests"](../../../../docs/development/VALIDATION_RUNBOOK.md#5-optional-environment-dependent-local-tests) |
| D17 — An operator's multi-line steps are make targets | the three quickstarts of D10; the runbook's section of D16; the `Makefile` targets' help |
| D18 — The provisioning image installs its Ansible collections from committed archives | [`images.md`, "Images"](../../../../docs/guidance/repository/images.md#images); [the collections' README](../../../../provisioning/compute/service/collections/README.md); [`market-change-workflow`, "Public repository content checks"](../../../specs/market-change-workflow/README.md#public-repository-content-checks); [`AGENTS.md`, "Exceptions to shared guidance"](../../../../AGENTS.md#exceptions-to-shared-guidance) |
| Defects fixed outside the stated scope | none: each is held by its test |
| Roadmap currency | none: no goal or gap row of [`docs/development/ROADMAP.md`](../../../../docs/development/ROADMAP.md) names environment reads, the operator Compose stacks or this change |
| Campaign index currency | the change's row of `openspec/changes/README.md`, under "Independent active changes", set to `in closeout`; no campaign or graph line, and no other row depends on the change. The unowned rows stay unowned: the registry's loader, the deployment targets, which no longer name `deploy-compose`, the packaged `seller` profile, the runbook's shell blocks, the admin key's missing requirement and `test_pack_chart.py` |
