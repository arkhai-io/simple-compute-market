# Tasks

## 1. The identity kit reads a signing credential from a file

Delivers the one credential-file reader every signing service uses, and the refusal of the
retired variable (D10; `marketplace-identity`, "A signing service reads its credential from
a file its configuration names"). Touches `kit/identity` only.

- [x] 1.1 Add `kit/identity/src/market_identity/credential_file.py`: given a path and the
      configured principal, read the file once, build the signer for the principal's
      scheme (`ed25519`, `eip191`), and refuse when the signer's principal is not the
      configured one, or when the file is missing, unreadable or empty. A refusal names
      the path and the configured principal, never the file's content. It reads a plain
      path, with no owner or mode check, since a Kubernetes Secret volume is root-owned
      (D10); the strict `secret_file.v1` provider stays the operator's (D2). The
      registry's reader (`core/registry/src/core_registry/main.py`) is the behaviour to
      match, trailing-newline handling included. Verify by unit tests in
      `kit/identity/tests/unit/test_credential_file.py`: each scheme loads; another key's
      file is refused naming the configured principal; a missing and an empty file are
      refused naming the path; no refusal's text contains the secret.
      Done: `load_credential_file(path, principal)` raises `CredentialFileError` (a
      `ValueError`) naming the path and `<scheme>:<identifier>`, and drops the scheme's own
      decoding error (`from None`) so nothing raised while decoding reaches a log; the
      credential is `read_text(encoding="utf-8").strip()`, as the registry reads it. Unit
      (`kit/identity/tests/unit/test_credential_file.py`): both schemes load with a trailing
      newline; another key's file (named `<scheme>:<identifier>`), a missing, an empty and
      an unreadable path (a directory), a file that is not UTF-8, and a credential of the
      wrong scheme are refused; no refusal's text holds the
      credential. Passed; at the round's base it fails at collection (the module is new).
- [x] 1.2 Add to the same module the startup check that refuses when
      `ARKHAI_IDENTITY_CREDENTIAL` is set in the process environment, naming
      `credential_file` as the setting that replaced it (D10; the scenario "The retired
      variable is still set"). Verify by unit tests in the same file: set, the check
      refuses naming `credential_file` and not the value; unset, it passes.
      Done: `refuse_retired_credential_variable(environ=None)` refuses the variable set,
      even empty, naming `credential_file` and not the value. Unit, same file: set, set
      empty, unset, and the process environment by default. Passed.
- [x] 1.3 Bump `kit/identity`'s version once for the change, as a minor before 1.0.0
      (`docs/guidance/repository/package-versions.md`, "Before 1.0.0"), and verify with
      `make check-version-bumps`.
      Done: 0.8.0 → 0.9.0. Outside the plan, as the bump forces it: the 25 projects pinning
      `arkhai-kit-identity==0.8.0` exactly moved to `==0.9.0` ("One bump per unit of work":
      exact pins move with the bump), which changes each one's wheel at a version
      `marketplace-v0.5.0` recorded, so `make check-release-versions` refused 24 of them
      ("A version changes when its contents change"). Every project in the closure of exact
      pins from `kit/identity` is bumped once, its own exact pins moved in turn: 29 packages.
      The ones a later section bumps take that section's planned size now — minor for
      `core/storefront` (2.2, 0.22.0), the VM (0.33.0), bare-metal (0.34.0) and API-credits
      (0.25.0) storefronts (3.6), the provisioning service (4.2, 0.31.0) and
      `core/storefront-client` (10.2, 0.32.0) — so those tasks take no second bump; every
      other is a patch. `core/registry` is left for 5.2: its 0.10.0 on `dev` is unreleased
      and its pin move changes no recorded wheel. `make lock` relocked every project, each
      lock changing only internal versions and wheel names. `make check-version-bumps`,
      `make check-locks` and `make check-release-versions` (68 components against 0.4.0 and
      0.5.0) passed.
- [x] 1.4 Verification: the `kit/identity` unit suite (`make test-kits`), unit level, and
      `change-workflow run pre-commit administer-a-storefront-as-an-operator`.
      End-to-end: none exercises the kit alone; the lanes exercise it once sections 3–7
      compose it.
      Done: `make test` in `kit/identity` (its unit and library-integration tests), passed;
      `change-workflow run pre-commit`, which ran every suite (`make test-kits` among them),
      `check-packaging` and the workflow's checks, passed. End-to-end: none exercises the
      kit alone, as planned.

## 2. `core_storefront` resolves the storefront's signer from its credential file

Delivers the shared storefront signer on the file form, which every storefront's
composition root and in-pod CLI use (D10). Touches `core/storefront`.

- [x] 2.1 `IdentityConfig` in `core/storefront/src/core_storefront/identity_config.py`
      gains `credential_file`, and `resolve_storefront_signer` reads it through section 1's
      reader in place of the environment variable; its refusal of any credential but
      `[Identity.principal]`'s is kept. Raise `core/storefront`'s lower bound on
      `kit/identity` to the version 1.3 sets and relock the projects it changes (`make
      lock`). Verify by unit tests in `core/storefront/tests/unit/`: the signer is built
      from the named file; a file holding another key is refused naming the principal; a
      configuration naming no `credential_file` is refused naming the setting.
      Done: `IdentityConfig` holds `scheme`, `identifier` and an optional `credential_file`;
      `resolve_storefront_signer(config)` takes no credential and refuses a configuration
      naming none (`Identity.credential_file is required`) with the kit's
      `CredentialFileError`, a `ValueError` as before. `core/storefront` already pins
      `arkhai-kit-identity==0.9.0` (1.3) and was relocked there. Unit
      (`core/storefront/tests/unit/test_identity_config.py`): built from the named file,
      which neither `repr` nor the model's dump holds; another key's file refused naming the
      principal; no `credential_file` refused naming the setting. `make test` in
      `core/storefront`: passed. The signature change breaks the three storefronts' callers
      until section 3 lands, so sections 2 and 3 ran pre-commit together and are committed
      one after the other.
- [x] 2.2 Bump `core/storefront`'s version once for the change (minor), and verify with
      `make check-version-bumps`.
      Done in section 1 (1.3): 0.21.0 → 0.22.0, the minor this task plans.
- [x] 2.3 Verification: the `core/storefront` unit suite (`make test-core`), unit level,
      and pre-commit. End-to-end: none alone; section 3's storefronts compose it.
      Done: `make test` in `core/storefront` (unit and library integration), passed;
      `change-workflow run pre-commit`, run over sections 2 and 3 together, passed. End-to-end:
      none alone, as planned.

## 3. The three storefronts start from `credential_file`

Delivers the VM, bare-metal and API-credits storefronts, and their in-pod CLIs, reading
their credential from `Identity.credential_file` and refusing the retired variable (D10;
`marketplace-identity`'s new requirement, its scenarios "A storefront starts from its
credential file", "The file holds another key" and "The retired variable is still set").
Touches the three storefront packages.

- [x] 3.1 VM storefront: `domains/vms/storefront/src/market_storefront/utils/config.py`
      drops `IDENTITY_CREDENTIAL_ENV`; `resolve_marketplace_signer` and
      `IdentityConfigDeclaration` take `credential_file`; `settings.toml` documents it;
      the composition root (`server.py`, through `startup_refusal.py`) runs section 1.2's
      check before anything else; `groups/config.py`'s configuration template names
      `credential_file` in place of the variable; `cli_common.py`'s in-pod signer reads
      the same file. Verify by application-integration tests through the typed client in
      `domains/vms/storefront/tests/integration/`: a storefront given its file starts and
      its signed system status verifies under `[Identity.principal]`; a file holding
      another key refuses startup before serving; the variable set refuses startup naming
      `credential_file`; an in-pod administrator command run with only
      `Identity.credential_file` signs as the storefront.
      Done: `credential_file` is `[Identity] credential_file`, read by `get_identity_config`;
      `IdentityConfigDeclaration.principal` is typed `Identity`, since `IdentityConfig` now
      carries the path. `startup_refusal.refuse_retired_signing_variable` raises
      `StorefrontStartupError`, run first in `_build_vm_services`, and the signer is now
      resolved before the database is checked or opened. `settings.toml` and the
      `config init-user` template name the setting. `cli_common.admin_client` and every
      other in-pod signer already resolve through `resolve_marketplace_signer`, so they read
      the same file. Application integration through the typed client
      (`tests/integration/test_credential_file.py`): started from its file, the signed
      status verifies under `[Identity.principal]`, and neither the settings read nor the
      log holds the credential; another key's file refused by the lifespan with no
      database client, container or loop; the variable set refused naming
      `credential_file` before the database exists; `pool-override list` run in-process against the app served on loopback, the
      storefront's principal its one administrator, admitted and verified. Unit
      (`tests/unit/test_config_loader.py`): `get_identity_config` carries the file's path;
      the refusals themselves are core's (2.1). Passed.
- [x] 3.2 Bare-metal storefront:
      `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/config.py` drops
      `IDENTITY_CREDENTIAL_ENV` and `identity_credential()` for `credential_file`;
      `runtime.py`, `admin_cli.py` and `settings.toml` follow; its startup refusal
      (`startup_refusal.py`) runs section 1.2's check. Verify by the same four cases in
      `domains/bare_metal/storefront/tests/integration/`.
      Done: `StorefrontIdentitySettings.credential_file`; `signer()` takes no credential;
      `build_runtime_from_configuration` loses its `credential` parameter and runs
      `startup_refusal.refuse_retired_signing_variable` (`BareMetalStartupError`) before
      reading any configuration; `admin_cli` names `credential_file` when the identity
      cannot be resolved. Application integration
      (`tests/integration/test_credential_file.py`): the first three cases; the in-pod
      case is the existing `tests/test_pool_override_cli.py`
      `test_it_signs_as_the_configured_identity_at_the_configured_url`, now signing from
      the file, against the app served on loopback. `tests/test_app_composition.py`'s
      two credential cases, which the new file repeats, are removed. Unit
      (`tests/test_config_loader.py`): the settings hold only the path, and the signer
      resolves from it. Passed.
- [x] 3.3 API-credits storefront:
      `domains/apicredits/storefront/src/apicredits_storefront/utils/config.py`, `cli.py`,
      `startup.py` and `settings.toml` take `credential_file`, and its startup runs section
      1.2's check. Verify by the first three cases in
      `domains/apicredits/storefront/tests/integration/` (it has no administrator CLI).
      Done: `[identity] credential_file`, read by `resolve_identity_config`;
      `resolve_identity_signer()` takes no environment; `startup_refusal`'s
      `refuse_retired_signing_variable` runs first in `_build_api_credit_services`.
      Application integration (`tests/integration/test_credential_file.py`, over
      `test_alkahest_release_conditions.py`'s storefront): the first three cases, the
      signed status read through the typed client. `make test`: 320 passed.
- [x] 3.4 Move every existing test of the three storefronts that sets
      `ARKHAI_IDENTITY_CREDENTIAL` to a credential file in its temporary directory, through
      one fixture per suite, and verify that `rg ARKHAI_IDENTITY_CREDENTIAL domains/` then
      finds only the refusal's own tests and `domains/vms/buyer`'s note that a buyer
      refuses the variable, which is unchanged.
      Done: each suite takes its credential through one helper: `tests/credential_files.py`
      in the VM and API-credits storefronts, and `credential_file` in bare metal's
      `tests/storefront_configuration.py`, which `publishable_configuration` writes beside
      the database; the VM unit test names a path it never reads. `rg
      ARKHAI_IDENTITY_CREDENTIAL domains/` then finds the refusal's own
      docstrings in the three `startup_refusal.py`, API credits' `test_server_composition.py`
      clearing it so the refusal does not come first, `domains/vms/buyer`'s note, and the
      comments of the committed storefront configurations, which section 7 (7.1) rewrites.
- [x] 3.5 Regenerate the storefronts' values-schema definitions with `make
      helm-values-schema`, so `Identity.credential_file` is in each chart's schema, and
      verify each storefront's committed-definition test passes
      (`market_storefront.values_schema`, `arkhai_bare_metal_storefront.values_schema`).
      Done: `make helm-values-schema` added `Identity.credential_file` to the storefront,
      bare-metal and umbrella schemas (`helm/values.schema.json`), and, since the VM
      declaration's `principal` is now `Identity`, its identifier's length bounds. The VM
      storefront's `test_identity_is_closed_to_its_public_keys_at_every_level` admits
      `credential_file`. The schema files are packaged chart files, so the charts' bump is
      section 6's (6.1). The committed-definition tests of both storefronts
      (`test_values_schema.py`) pass.
- [x] 3.6 Raise each storefront's lower bounds on `kit/identity` and `core/storefront`,
      relock (`make lock`), and bump each storefront package's version once for the change
      (minor; its configuration's meaning changes, `package-versions.md`, "Before
      1.0.0"); verify with `make check-version-bumps` and `make check-locks`.
      Done: the storefronts' `arkhai-kit-identity==0.9.0` pins moved in section 1, and so did
      their minor bumps (VM 0.33.0, bare metal 0.34.0, API credits 0.25.0); their lower bound
      on `core/storefront` is raised to `>=0.22.0`, and `make lock PROJECTS=...` relocked the
      three. `make check-version-bumps` and `make check-locks`: passed.
- [x] 3.7 Verification: the VM storefront, bare-metal storefront and API-credits storefront
      suites (`make test-domains`), unit and application integration, and pre-commit.
      End-to-end: `storefront`, `e2e_deal`, `e2e_bare_metal_deal` and `e2e_credits_deal`
      exercise each storefront starting from its file once section 7 moves the stacks to
      it.
      Done: each storefront's `make test` (unit and application integration), passed;
      `change-workflow run pre-commit` over sections 2 and 3, every suite included, passed
      (its first run refused `admin_cli.py`'s local import for want of a reason beside it,
      since given). End-to-end: confirmed as planned. Until section 7 lands, the Compose
      stacks still hand the storefronts `ARKHAI_IDENTITY_CREDENTIAL`, which they now
      refuse, so no lane starts on a commit between this one and section 7's.

## 4. The provisioning service reads its credential from `credential_file`

Delivers the provisioning service on the file form (D10; the same requirement's scenarios
for a service). Touches `provisioning/compute/service`.

- [x] 4.1 `provisioning/compute/service/src/compute_provisioning_service/config.py` and
      `identity.py` take `credential_file` through section 1's reader and run section 1.2's
      check at startup; `settings.toml`, `config/config-docker.yml`, `config/config-seller.yml`
      and `config/config-local.yml.example` name the setting in place of the variable.
      Verify by unit tests in `provisioning/compute/service/tests/unit/test_config.py`
      (the setting is read; the variable refused naming it) and an application-integration
      test in `provisioning/compute/service/tests/integration/` that the service started
      from its file answers a signed read verifying under its configured principal, and
      that a file holding another key refuses startup.
      Done: `resolve_identity_context(settings)` reads `identity.credential_file` through
      `load_credential_file`, refusing none named (`identity.credential_file is required`)
      and wrapping the kit's `CredentialFileError` into the `RuntimeError` its callers, the
      system status's `storefront_auth` among them, already catch; its `environ` parameter
      is gone. `identity.refuse_retired_signing_variable` raises the service's
      `RetiredSettingsError`, and the `refuse-retired-settings` startup step, first of the
      API's and the worker's, runs it after the retired settings. `settings.toml`
      documents the setting under `[identity]`; the docker, seller and local profiles and
      `config.yml`'s key list name it. The system status's `storefront_auth` read takes
      the startup step's signer (`identity_context.provider`) where it resolved the
      identity again on every read, so the file is read once. Unit
      (`tests/unit/test_config.py`): the signer read from the file under both schemes;
      a missing `identity`, `identity.credential_file`, `storefront_identity`,
      `storefront_site_id` and `admin_identity` each named; a file the kit refuses raised
      as the `RuntimeError` the callers catch; the variable refused as a
      `RetiredSettingsError` naming `credential_file`. The refusals' own wording is the
      kit's, tested there (1.1). Application
      integration (`tests/integration/test_credential_file_startup.py`): the composition
      root, in a process of its own over a migrated SQLite database and configured through
      the loader's environment layer, runs its whole lifespan from its file and answers
      the administrator's signed `GET /api/v1/system/health` through the typed client,
      verified under its principal; another key's file, and the variable set, each refuse
      the start before the lifespan completes, naming the file and principal, or
      `credential_file`, and neither prints the credential. The suite's `conftest.py` injects its identity context, so a test of the
      composition root's own resolution has to run in a process of its own, as
      `test_admission_settings_startup.py` does. `change-workflow run test-before`: the
      three fail at the round's base, where the service reads only the variable.
- [x] 4.2 Raise its lower bound on `kit/identity`, relock, and bump its version once
      (minor); verify with `make check-version-bumps` and `make check-locks`.
      Done in section 1 (1.3's cascade): its `arkhai-kit-identity==0.9.0` pin and its
      minor bump, 0.30.1 → 0.31.0, and its relock. `make check-version-bumps` and `make
      check-locks`: passed.
- [x] 4.3 Verification: the provisioning service's suite (`make test-compute-provisioning`),
      unit and application integration, and pre-commit. End-to-end: `provisioning`,
      `provisioning_security`, and every deal lane (`e2e_deal`, `e2e_bare_metal_deal`),
      once section 7 moves the stacks.
      Done: the service's suite is `make test-provisioning` (`make
      test-compute-provisioning` is the `provisioning/compute` library's, which passed
      too): unit 756 passed, integration 721 passed. Pre-commit ran over sections 4 and 5
      together, which touch disjoint projects: every suite passed, and `make
      check-repository` refused one docstring's history wording, since reworded, after
      which it passed. They are committed one after the other. End-to-end: confirmed as planned; until section 7 lands the stacks still
      hand the service the variable, which it now refuses.

## 5. The registry adopts the kit's reader

Delivers one credential-file form across the repository: the registry's own reader is
replaced by section 1's, its setting `registry_authority_credential_file` unchanged (D10).
Touches `core/registry`.

- [x] 5.1 `core/registry/src/core_registry/main.py` reads its credential through
      `market_identity.credential_file`, and the duplicate reader it held is removed; the
      configuration key and its meaning are unchanged, so no configuration bump is owed.
      Verify by the registry's existing startup tests in `core/registry/tests/`, which
      already cover a matching key and another key, passing unchanged.
      Done: the lifespan builds its signer with `load_credential_file`; the refusal of a
      mismatched key is now the kit's `CredentialFileError` naming the file and the
      principal, where it was a `RuntimeError` naming neither, and an unreadable or empty
      file is named too. Differs from the plan: the existing startup tests cover only the
      matching key (`tests/integration/conftest.py`'s `configure_startup`, used by
      `test_registry_descriptor.py`'s lifespan tests, which pass unchanged); none covered
      another key, so `tests/integration/test_authority_credential_file.py` adds it,
      application integration through the lifespan over the migrated database. It fails
      at the round's base on collection, the kit module being new, and at section 3's
      commit (`test-before --at 6ffe3a67e`) on the old reader's unnamed `RuntimeError`.
- [x] 5.2 Raise its lower bound on `kit/identity`, relock, and bump its version once
      (patch: no interface or configuration change); verify with `make
      check-version-bumps` and `make check-locks`.
      Done: its `arkhai-kit-identity==0.9.0` pin moved in section 1; 0.10.0 → 0.10.1, and
      `make lock` relocked `core/registry` and `core/buyer`, whose lock holds the
      registry. `make check-version-bumps` and `make check-locks`: passed.
- [x] 5.3 Verification: `make test-registry`, application integration, and pre-commit.
      End-to-end: `registry`, and every lane's publication, which reads the registry's
      signed answers.
      Done: `make test-registry`: unit 421 passed, integration 386 passed (362 skipped, the
      PostgreSQL variants with no server). Pre-commit ran with section 4's (4.3), passed.
      End-to-end: confirmed as planned.

## 6. The charts mount the credential Secret and render its path

Delivers deployments that upgrade with unchanged values (D10; the scenario "A chart deploys
from existing values"). Touches `helm/charts/storefront`, `helm/charts/bare-metal-storefront`
and `helm/charts/provisioning`.

- [x] 6.1 The storefront chart (`helm/charts/storefront/templates/_helpers.tpl`,
      `templates/deployment.yaml`), the bare-metal chart
      (`helm/charts/bare-metal-storefront/templates/_helpers.tpl`, `values.yaml`) and the
      provisioning chart (`helm/charts/provisioning/templates/deployment.yaml`) keep
      `identity.credentialSecret.{name,key}`, mount that key read-only as a file, and
      render `credential_file` as the path derived from the mount, as the registry chart
      does (`helm/charts/registry/templates/deployment.yaml`) and as `configuration.md`'s
      "A private CA is mounted once, and each client names it" derives it; no chart renders
      `ARKHAI_IDENTITY_CREDENTIAL`. Bump each chart's version once (minor).
      Done: each chart mounts `identity.credentialSecret`'s key read-only at
      `/var/run/secrets/arkhai/<storefront|provisioning>-identity/credential`, the
      registry's form (`storefront.credentialFile`, `bare-metal-storefront.credentialFile`,
      `provisioning.credentialFile`), and renders that path as `credential_file`. The
      two storefront charts derive `Identity.credential_file` into the rendered
      configuration as they derive the CA bundle's path (`deriveCredentialFile`): a
      configuration stating the same path, in any spelling, keeps it, and another is
      refused naming both. The storefront mounts sit in the shared config mounts, so
      the migration init container and the payments and mediation check pods mount the
      file as the storefront does, and the environment helpers render only
      `XDG_CONFIG_HOME`. The provisioning chart renders `identity` as the principal plus
      the mounted path, the whole `identity` being the chart's, and its values schema
      refuses a `config.identity.credential_file`, which that would otherwise replace
      without a word; its migration init container, which reads only the database
      settings, mounts no credential, where it was given the variable. Versions: storefront 0.5.1 → 0.6.0, bare metal 0.5.0 →
      0.6.0, provisioning 0.2.0 → 0.3.0, and the umbrella 0.8.0 → 0.9.0 with its
      dependency pins, since its packaged schema (3.5) and subcharts change. The four
      services' `settings.toml` examples of `credential_file` (sections 3 and 4) now name
      these mounted paths. Outside the plan: `deployment-state`'s "Independently
      deployable bare-metal seller role" and "A storefront's configuration reaches it
      through its configuration system" said the bare-metal chart injects the credential
      through the environment, and admitted it there as kept from the loader; the change
      now carries a `deployment-state` delta (`specs/deployment-state/spec.md`) modifying
      both to D10's form, the credential a file its configuration names and the
      environment the configuration directory alone.
- [x] 6.2 Verify by chart render tests (`docs/guidance/repository/chart-render-tests.md`)
      in `helm/charts/storefront/tests/test_render.py`,
      `helm/charts/bare-metal-storefront/tests/test_render.py` and the provisioning chart's
      cases in `helm/scripts/test-render.sh`: rendered from the existing values, each
      Deployment mounts the Secret's key read-only, its rendered configuration names the
      mounted path, and no container's environment carries the variable; and
      `helm/tests/test_release_topology.py` passes unchanged values.
      Done: `helm/charts/storefront/tests/test_render.py`, over the defaults, the local
      release and every rendering fixture: the migration and the storefront container
      each mount the credential volume read-only, a credential volume renders, every
      agent's `Identity.credential_file` is the mounted file, and no manifest names the
      variable; over the defaults the volume is Bob's existing Secret and key. A stated
      same path is kept and another refused naming both; the payments check pod mounts
      the credential volume too. The bare-metal chart's test the same over the
      production example and the defaults, the volume being the values' Secret and key,
      its environment assertions now `XDG_CONFIG_HOME` alone, and its
      development-configuration test expecting the derived path. The provisioning
      chart's (`helm/charts/provisioning/tests/test_render.py`), over the defaults and
      another Secret and key: the application container mounts the volume read-only,
      the volume is that Secret's key at `credential`, the migration mounts none, the
      profile's `identity` is the principal and the mounted file, and no manifest names
      the variable; a stated `config.identity.credential_file` is refused by the schema.
      `test-render.sh`: no default or wallet-free manifest names the variable, the
      storefront's credential mounts as a file, and each Deployment references its
      credential Secret by `secretName`. `test_release_topology.py`, over the existing
      values: the payments check pods' environment is `XDG_CONFIG_HOME` alone, and the
      provisioning principal comparisons read the principal beside the rendered
      credential path, which they check is the mounted file. A chart test of an empty
      Secret name is the values schema's refusal, already held, so none was added.
- [x] 6.3 Verification: `make test-deployment-packaging`, and pre-commit. End-to-end: the
      helm kind's scenarios (`contracts`, `e2e_alkahest_escrow_codecs`,
      `e2e_alkahest_trusted_oracle`) run against the charts' deployment, so a service that
      refuses its mounted credential fails them; none exercises the credential itself, and
      none is owed.
      Done: `make test-deployment-packaging`, with the VM and bare-metal storefront and
      registry loaders present, passed; `make check-version-bumps` and `make
      check-release-versions` passed; `change-workflow run pre-commit`, every suite
      included, passed. End-to-end: confirmed as planned. For section 7: the bare-metal
      chart's development-configuration test renders `storefront.dev.toml` as written,
      so a `credential_file` it names must be the chart's mounted path, which the
      Compose stacks then mount at too; and `chart-render-tests.md`'s description of
      each chart test's assertions gains the credential mount (7.3).

## 7. The stacks, lanes and documents use the credential file

Delivers every Compose stack and lane on the file form, and the description of it (D10).
Touches the compose files, `dev-env/`, the storefronts' committed configurations, the
end-to-end configuration and the documents below.

- [x] 7.1 Each `dev-env/identities/*.identity.env` a stack binds becomes a key file
      beside it, `<name>.eip191` (reusing one that already holds the same key, such as
      `provisioning.eip191`), mounted read-only by `compose.vms-local.yml`,
      `compose.bare-metal-local.yml` and `compose.apicredits-local.yml` in place of its
      `env_file`, and named as `credential_file` by the storefronts' committed
      configurations (`domains/vms/storefront/storefront.alice.toml`,
      `storefront.bob.toml`, `storefront.alice.lane.toml`, `storefront.bob.lane.toml`,
      `domains/bare_metal/storefront/storefront.dev.toml`,
      `domains/apicredits/storefront/storefront.credits.toml`,
      `storefront.credits.lane.toml`) and the provisioning profiles
      (`dev-env/provisioning/config-*-site.yml`); the retired `*.identity.env` files are
      deleted. `dev-env/bare-metal/buyer.identity.env` is the buyer's, which D10 does not
      reach, and stays. `dev-env/identities/README.md`'s table and its paragraph on the
      one secret in the environment are rewritten for the key files. Verify by
      `scripts/tests/test_committed_stack_values.py` (each pin matches the key file its
      stack binds), `scripts/tests/test_lane_compose.py`,
      `scripts/tests/test_bare_metal_compose.py`,
      `tools/payments-lane-double/tests/integration/test_lane_env.py` and
      `e2e-tests/tests/unit/test_domain_stack_configuration.py`, updated where they
      assert the variable, and `e2e-tests/config/config-docker.yml`,
      `config-vms-lane.yml`, `config-bare-metal-lane.yml` and `config-apicredits-lane.yml`
      updated where they name it.
      Done: `bob.eip191`, `alice.eip191`, `api-credits.eip191` and
      `provisioning-alice.ed25519` hold the value their `.identity.env` held;
      `provisioning.eip191` already held provisioning's. Differs from the plan: Alice's
      and the credits storefront's keys equal `registry-b.eip191`'s and
      `registry-a.eip191`'s, which were not reused, so each mount names the role it
      binds and a storefront and a registry never share a file; and all eight
      `*.identity.env` were deleted, the three administrator ones bound by no stack.
      The overlays mount each key read-only at
      `/var/run/secrets/arkhai/storefront-identity/credential` or
      `/var/run/secrets/arkhai/provisioning-identity/credential`, the charts' paths,
      which the seven storefront configurations and three site profiles name.
      Static configuration tests (`make test-release-tooling`, 1545 passed):
      `test_committed_stack_values.py`'s new test reads each stack's storefronts'
      `credential_file`, the key mounted there, and checks it signs as the configured
      principal, and the site test reads the mounted key the same way;
      `test_lane_compose.py` and `test_bare_metal_compose.py` hold each storefront's
      environment to `XDG_CONFIG_HOME` (and the lanes' `PYTHONPATH`), the latter the
      bare-metal mounts; `test_multi_storefront_compose.py` compares the site's
      principal without its credential path. `make test-e2e-unit` (1779 passed),
      `test_domain_stack_configuration.py` asserting the bare-metal mounts and that no
      `env_file` remains, and each lane runner's seller credential read from the key
      file; `make test-payments-lane-double` (101 passed), `test_lane_env.py` reading
      the key files. `test-before` at the round's base: `test_domain_stack_configuration.py`
      (4 failed) and `test_lane_env.py` (1 failed) fail on the missing key files; for
      `scripts/tests/test_committed_stack_values.py` the hook's environment cannot
      import `market_identity` (it fails collecting, `TEST_BEFORE_DIST=dist-identity`
      included), so it shows nothing for that file.
      Outside the plan: `compose/seller.yml`, the seller's production stack, also moves
      to the file form, mounting `SELLER_IDENTITY_CREDENTIAL_FILE` and
      `SELLER_PROVISIONING_IDENTITY_CREDENTIAL_FILE` at the two paths, the packaged
      `config/config-seller.yml` naming provisioning's `identity.credential_file`
      (the provisioning service is already 0.31.0 against `dev`). Its provisioning
      principals were set as `identity.principal.*` and `*.principals`, which the
      service never reads, so the stack could not start: they are now
      `PROVISIONING_{IDENTITY,STOREFRONT_IDENTITY,ADMIN_IDENTITY}__{SCHEME,IDENTIFIER}`,
      each identifier quoted, since the loader reads a variable as TOML and an
      unquoted `0x…` identifier as a number (checked by loading the seller profile
      with those variables). They remain application settings in the environment, as
      before; moving them into a profile is the stack's own change.
- [x] 7.2 Bring up each lane's stack locally (`docs/development/VALIDATION_RUNBOOK.md`) and
      verify that every storefront and provisioning service starts from its file and the
      lane's deal scenario passes.
      Done, narrowed: the lanes' fixed project names and host ports would collide with
      any other change's lane on this host, so no lane ran here; their deal scenarios
      are validation's end-to-end kinds (7.4). Instead, with this change's images
      (`IMAGE_SUFFIX=-administer-a-storefront-as-an-operator`), each signing service
      ran alone under a project of its own (`docker compose -p aso-startup-… run
      --no-deps`, no ports published) over its lane's files: `bob-storefront`,
      `alice-storefront`, `provisioning`, `alice-provisioning`, `bare-metal-storefront`,
      `bare-metal-provisioning` and `credits-storefront` each reached "Application
      startup complete" from its mounted file, the only errors its absent
      dependencies; every container and volume was removed. Found on the way:
      `domains/apicredits/compose.yml` names its `apicredits-service`,
      `apicredits-sample-app` and `apicredits-storefront` images without
      `${IMAGE_SUFFIX:-}`, unlike every other stack, so a lane with a suffix runs
      whatever unsuffixed image the host holds; the check overrode the image outside
      the repository. Not fixed here: the release-image checks of the lanes read
      those names.
- [x] 7.3 Documents, written against what sections 1–7 landed:
      `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Kubernetes: ConfigMap and Secret
      mounting" and "Per-domain stack composition"; `openspec/specs/marketplace-identity/configuration.md`,
      a new "## The signing credential file"; `docs/seller-quickstart.md`, "Prerequisites"
      and "5. Bring it up"; `docs/bare-metal-seller-quickstart.md`, "Prepare service
      credentials"; `docs/guidance/repository/service-configuration.md` where it names the
      variable; the sentence of `openspec/specs/storefront-publication/configuration.md`'s
      bare-metal CLI paragraph naming the variable (the paragraph is rewritten in
      section 12); and `AGENTS.md`'s "Exceptions to shared guidance" row for
      `configuration.md`'s secrets rule, shrunk to D10's form. Verify with `rg
      ARKHAI_IDENTITY_CREDENTIAL` outside the change's own directory finding only the
      refusal, its tests, the buyer's note and the buyer's env file, and with `make
      check-doc-citations CHANGE=administer-a-storefront-as-an-operator` and `make
      check-guidance`.
      Done: each named document, and beyond the list `dev-env/identities/README.md`
      (its credential-file paragraph now names the kit reader every storefront,
      provisioning service and registry reads through), `chart-render-tests.md` (the
      three charts' credential assertions), `docs/seller-quickstart.md`'s configuration
      example and its bring-up's principal variables, which it never named. The
      documents name the storefronts, provisioning and the registries, not every
      signing service: the API-credit authority reads `site_signing_key_file` its own
      way and the gated middleware still accepts `IDENTITY_CREDENTIAL`, neither in
      D10's reach. Only the storefronts and provisioning refuse the variable; the
      registry never read it. Outside the plan: the unowned row in
      `openspec/changes/README.md` on the credential being the one secret delivered as
      a variable is removed, since D10 decides that delivery. `rg
      ARKHAI_IDENTITY_CREDENTIAL` outside this change finds the refusals and their
      tests, the charts' and stacks' absence checks, the documents describing the
      refusal, the buyer's note and env file, and two other changes' records
      (`check-storefront-environment-reads`' design, which D10 says reverifies, and
      `add-persistent-buyer-profiles`' completed task). `make check-doc-citations` and
      `make check-guidance` pass.
- [x] 7.4 Verification: `make test-e2e-unit`, `make test-release-tooling`, the payments
      lane double's suite (`make test-payments-lane-double`), 7.2's local lanes, and
      pre-commit. End-to-end: `storefront`, `registry`, `provisioning`, `e2e_deal`,
      `e2e_bare_metal_deal` and `e2e_credits_deal`: every service of every lane starts from
      its credential file.
      Done: the three suites passed as 7.1 gives them, 7.2's startup check as it gives
      it, and `change-workflow run pre-commit`, every suite included, passed.
      End-to-end: confirmed as planned; the lanes' deal scenarios are the first run of
      the stacks whole on the key files, which 7.2 did not run, so validation's
      `e2e_deal`, `e2e_bare_metal_deal` and `e2e_credits_deal` are this section's deal
      evidence. A lane run with an image suffix runs the API-credit lane's unsuffixed
      images (7.2).

## 8. `core_storefront`'s administrator identity: subjects, inactive principals and the status field

Delivers the shared pieces of D9 and D4: the refusal of a principal under two subjects, the
per-subject trust, the report of configured principals not durably active, and the status
model's `identity` field. Touches `core/storefront`.

- [x] 8.1 Add to `core/storefront/src/core_storefront/identity_config.py` the check of a
      whole configured administrator map that refuses a principal named under two
      subjects, naming both, and the trust built as the union of each subject's one- or
      two-principal set (D9). Verify by unit tests in `core/storefront/tests/unit/`: three
      subjects are admitted, each admitting its own principals; a subject naming three
      principals is refused; a principal under two subjects is refused naming both.
      Done: `administrator_trust(administrators, *, section=...)` takes each subject's
      principals, refuses a subject naming none or more than two (naming it) and a
      principal under two subjects (naming the section, the principal and both subjects), every
      problem in one `AdministratorConfigurationError` (a `ValueError`), and returns an
      `AdministratorTrust`: `subjects`, `allows`, and `identities` in subject order for
      bare metal's evidence readers. `section` names the setting as each storefront
      spells it (`[Identity.administrators]`, API credits' `[identity.administrators]`).
      Unit (`tests/unit/test_identity_config.py`): four principals under three subjects
      each admitted and another not; three principals and none refused naming the
      subject; one principal under two subjects refused naming both and not the other.
      Passed.
- [x] 8.2 `core/storefront/src/core_storefront/identity_authority.py` and
      `service_peers.py` (`seed_service_peers`) report every configured principal that
      durable state does not hold as active, with its authority, subject, principal and
      cause, `never_bound` or `not_active` (D4); the existing refusals of configuration
      dropping a durable primary or an active overlap are unchanged. Verify by
      library-integration tests over the durable authority in `core/storefront/tests/`:
      a second principal under an initialized subject reads `never_bound`; a rotated-out
      principal left in configuration reads `not_active`; an active one is not listed; a
      dropped durable primary still refuses.
      Done: `InactiveConfiguredPrincipal` (`authority`, `subject`, `principal`, `cause`,
      `as_status()`), `IdentitySubjectStatus.inactive_configured(configured, now=)`, the
      cause `not_active` when the subject ever bound the principal, else `never_bound`,
      and `warn_inactive_configured(entries, log)`, one warning each. `seed_service_peers`
      and `ServicePeerTrust.seed` return the report after the unchanged coverage check,
      and `ServicePeerTrust.inactive_configured(now=)` computes it from the loaded records
      for the status read, never SQLite, so an overlap's end shows with no reload; a peer
      whose site the trust cannot answer for contributes nothing. The administrators'
      seeding is the VM storefront's (`initialize_administrator_identities`, 9.1), so
      core's part is the status method it calls. Library integration
      (`tests/integration/test_service_peers.py`, real migrated SQLite): a second
      principal under a seeded peer `never_bound` from seeding and from the trust's
      memory, admitting nothing; during an overlap none listed, past it the old principal
      `not_active` from memory and from a reseed; and, in
      `tests/integration/test_identity_authority.py`, an administrator subject's
      never-bound principal and its `as_status()` form. A dropped durable primary still
      refusing is the existing `test_seeding_after_a_rotation_keeps_the_durable_principals`,
      unchanged. Passed.
- [x] 8.3 Core's `HealthResponse` (`core/storefront/src/core_storefront/models/system_models.py`)
      declares `identity` with its `inactive_configured` list as required (D4). Verify by
      unit tests that the model serializes the list, an empty list included, and refuses
      to be built without it.
      Done, differing from the plan: `identity` is required on a new
      `SystemStatusResponse(HealthResponse)`, the status read's model, not on
      `HealthResponse` itself, which the unauthenticated liveness probes (`/health`,
      `/api/v1/system/health`) also return: required there, the probes would have to
      disclose configured administrator principals or send an empty list they never
      checked. `IdentityReportStatus` (`inactive_configured`, required) and
      `InactiveConfiguredPrincipalStatus` (`cause` a `never_bound`/`not_active` literal)
      are closed models. Unit (`tests/unit/test_system_models.py`): empty and one-entry
      lists serialize; absent, `null` and list-less `identity` refused; an unknown cause
      refused; `HealthResponse` carries no `identity`. Passed.
- [x] 8.4 Verification: the `core/storefront` suite (`make test-core`), unit and library
      integration, and pre-commit. End-to-end: none alone; section 9's storefronts serve
      it.
      Done: `make test` in `core/storefront`, 272 passed; pre-commit ran over sections 8
      and 9 together (9.7). End-to-end: none alone, as planned.

## 9. The three storefronts' administrator side

Delivers D9's list of administrators on every storefront, D4's startup warnings and status
field, and the evidence of D5's clarified party requirement (`storefront-publication`'s
"Every storefront admits a list of administrator subjects", the modified "Storefront
authorization bindings are durable" and "Storefront-owned principals rotate with bounded
overlap", and the renamed "A storefront's administrator never authenticates as a party and
acts through its own operations"). Touches the three storefront packages.

- [x] 9.1 VM storefront: `domains/vms/storefront/src/market_storefront/server.py` runs
      section 8.1's check over the whole administrator map before
      `initialize_administrator_identities` and `service_peer_trust.seed()`, and logs one
      warning per entry of section 8.2's report after seeding;
      `admission.py`'s status service returns the report as `identity`. Verify by
      application-integration tests through the typed client in
      `domains/vms/storefront/tests/integration/`: three administrators each admitted;
      two initialized subjects with different durable primaries naming one never-bound
      principal refused at startup naming both (22 F2); a second principal under an
      initialized subject warned at startup and listed by the signed status as
      `never_bound`; a rotated-out principal listed `not_active`; an administrator
      removed from configuration refused at once; a service peer asserting another site
      refused.
      Done: `admission.initialize_administrator_identities` checks the whole configured
      map through `administrator_trust` before seeding any subject, and returns the
      administrators' report; the lifespan adds the service peers' (`seed()`) and logs
      each through `warn_inactive_configured`, before serving. The check is the first
      step of `initialize_administrator_identities` rather than a call in `server.py`,
      so every caller of it, the tests' among them, checks the map before seeding.
      `admission.inactive_configured_principals(now=)` reads the administrators' durable
      state and the trust's memory, and the status route serves it as `identity`;
      `VmSystemStatusResponse` now extends core's `SystemStatusResponse` (8.3), so it is
      required. Application integration through the typed client
      (`tests/integration/test_administrator_subjects.py`, the real app and lifespan over
      the degraded startup's refused dependencies, restarted over one database): three
      administrators each admitted, none listed; two initialized subjects naming one
      never-bound principal refused at the second start naming both (22 F2); a second
      principal under an initialized subject warned at startup, listed `never_bound`, and
      its signed read refused 403; after a zero-overlap rotation the old principal left
      in configuration listed `not_active` and refused 403; a subject removed from
      configuration refused 403 after the restart; the `not_active` case's zero-overlap
      rotation goes through the rotation route before the restart. The
      service peer asserting another site is the existing
      `tests/integration/test_lifecycle_ends.py::test_a_report_of_a_reservation_outside_any_deal_is_acknowledged_and_records_nothing`:
      another site's peer is refused 403 and nothing is recorded. Passed; the unit
      doubles of `test_server_app_composition.py` and
      `test_admissibility_default_composition.py` now return an empty report. Left as
      it is: the status route also admits a site's service peer, which therefore reads
      `identity` too, configured administrator public principals among it, as it reads
      the rest of the VM status; the field is required, so withholding it would mean an
      empty report the storefront did not check. The administrators' report reads
      SQLite on the event loop, as their admission already does on every request.
- [x] 9.2 Bare-metal storefront: `config.py`'s `administrator_principals` becomes the
      per-subject map, and `admission.py`'s `storefront_trust` the union of section 8.1,
      in place of one two-principal set; the configuration form is unchanged.
      `models.py`'s `BareMetalHealthResponse` declares the required `identity`, its
      status route serves its service peers' report, and startup warns for each entry;
      `api.py`'s refusal of a rotation naming an administrator as not registered is kept.
      Verify by application-integration tests in
      `domains/bare_metal/storefront/tests/integration/`: three administrators each
      admitted; a principal under two subjects refused naming both; an administrator's
      key replaced through configuration admitted after restart and the old one refused;
      a rotation naming an administrator refused as not registered (22 F1); the signed
      status listing a never-bound service peer.
      Done: `BareMetalStorefrontSettings.administrator_trust()` (was
      `administrator_principals()`) folds through core's `administrator_trust`, refusing
      as `BareMetalConfigurationError`; `runtime.admin_principals` is that
      `AdministratorTrust`, which `storefront_trust` and the evidence readers
      (`identities`) take unchanged. `seed_service_peer_trust` returns the peers' report,
      which `server.py` logs; `runtime.status()` adds `identity` from the trust's memory,
      administrators never listed. Differing from the plan as 8.3 does: the status route
      returns a new `BareMetalSystemStatusResponse(BareMetalHealthResponse)`, `identity`
      required, and the liveness probes keep `BareMetalHealthResponse`. Application
      integration (`tests/integration/test_administrator_subjects.py`, the real app and
      lifespan from configuration files, restarted over one database): three subjects
      (the seller's own and two operators') each admitted and an unlisted principal
      refused 403; one principal under two subjects refused naming both; a subject naming
      old and new admits both, and after a restart naming only the new the old is refused
      403; a rotation naming the administrator refused 409 "not registered", the
      configured principal still admitted and the replacement refused; a second principal
      under the seeded service peer warned at startup and listed `never_bound`.
      `test-before` at the round's base (`TEST_BEFORE_DIST=dist-arkhai-core-storefront`):
      all five fail, the key-replacement and rotation cases only because the base status
      has no `identity`. The unit tests that build a runtime by hand still pass a
      `TrustedIdentitySet` as `admin_principals`, which serves `allows` and `identities`
      as the trust does; `tests/test_config_loader.py` reads the per-subject map. Passed.
- [x] 9.3 API-credits storefront: `utils/config.py`'s `resolve_admin_identities` and
      `admission.py` read `[identity.administrators.<subject>]` with `principals` and fold
      them through section 8.1; `retired_settings.py` refuses `identity.admin_principals`
      stated in any layer, naming `[identity.administrators]`; `settings.toml`, the
      compose profiles `domains/apicredits/storefront/storefront.credits.toml` and
      `storefront.credits.lane.toml`, `dev-env/identities/README.md`'s row for it, and
      `tests/integration/test_alkahest_release_conditions.py`'s fixture move to the new
      form; its status returns `{"identity": {"inactive_configured": []}}`. Verify by
      application-integration tests in `domains/apicredits/storefront/tests/integration/`:
      a second operator admitted; the retired list refused naming the new section; a
      principal under two subjects refused; the status's empty list.
      Done: `utils/config.resolve_administrators()` (was `resolve_admin_identities()`)
      reads `[identity.administrators.<subject>].principals`, requiring at least one
      subject as the flat list required one principal, and folds them through core's
      `administrator_trust(section="[identity.administrators]")`, a problem raised as the
      `RuntimeError` startup already raised; `retired_settings.RENAMED_SETTINGS` maps
      `identity.admin_principals` to `[identity.administrators.<subject>].principals`, so
      `require_startable_storefront` refuses it in any layer before the database opens.
      The packaged `settings.toml` drops its empty `[identity.admin_principals]`, which
      would otherwise refuse every start, for a commented example; both compose profiles
      name `[identity.administrators.storefront]`, the storefront's own principal, as
      the flat list did; `dev-env/identities/README.md`'s `api-credits.eip191` row names
      it. The status route returns core's `SystemStatusResponse`, `identity` always
      `{"inactive_configured": []}`. `tests/admission.py`'s `trust_administrators` builds
      an `AdministratorTrust`, one subject per principal. Application integration
      (`tests/integration/test_administrator_subjects.py`, the real app and lifespan):
      two operators' signed reads admitted beside the storefront's own subject, each
      status's `identity` the empty list, an unlisted principal refused 403; the retired
      list refused with `StorefrontStartupError` naming it and its replacement before the
      database client exists; one principal under two subjects refused naming both.
      `test-before` at the round's base: all three fail on behaviour, not collection.
      `make test`: 323 passed. The keys are described in
      `openspec/specs/storefront-publication/configuration.md`'s new "Administrator
      subjects", beside "System status", for all three storefronts, which no
      configuration document named before.
- [x] 9.4 D5: for each scenario of the renamed party requirement (opens a negotiation as
      a buyer, advances a negotiation, calls a seller route, interrupts a deal, API-credits
      negotiations read unsigned, reads a listing's negotiations), and for the scenarios
      the modified rotation and durability requirements keep unchanged (a VM administrator
      or service peer begins a rotation, a retirement naming another rotation, stale
      configuration during a rotation), name the existing application-integration test
      that proves it in the section's handoff, and add one where none does; no admission
      changes.
      Done, no admission changed. The party requirement's scenarios, in each storefront's
      `tests/integration/test_administrator_reach.py` unless named: opens a negotiation
      as a buyer, `test_a_party_route_refuses_the_administrator[POST
      /api/v1/negotiate/new]` on all three; advances a negotiation,
      `test_an_administrators_advance_is_recorded_as_the_administrators` on VM and API
      credits (bare metal serves no advance route; its administrator's negotiation
      control is force-accept); calls a seller route,
      `test_a_party_route_refuses_the_administrator[POST /api/v1/listings/{listing_id}/close]`
      on all three, which asserts the refusal and the negotiations unchanged, the refusal
      coming at admission before the route reads the listing; interrupts a deal, bare
      metal's `tests/integration/test_admin_interrupt.py::test_failure_ends_delivery_and_journals_a_delivery_end_filing`
      (the administrator distinct from the seller; the end request carries its reason,
      the filing is the storefront's own) and VM's
      `tests/integration/test_lifecycle_admin.py::test_admin_interrupt_obeys_entitlement_and_retries_filing_independently`,
      whose administrator is the seller's own principal, so it shows the record, not the
      distinction; API-credit negotiations read unsigned,
      `test_negotiation_reads_are_refused_unsigned_and_signed_by_a_buyer`; reads a
      listing's negotiations through the canonical client,
      `test_the_administrator_reads_a_listings_negotiations_through_the_client` on bare
      metal and API credits, and VM's
      `tests/integration/test_negotiations_api.py::TestListNegotiations::test_lists_threads`.
      The kept rotation and durability scenarios: a service peer begins a rotation, VM's
      `tests/integration/test_site_trust.py::test_a_sites_responses_and_callbacks_follow_its_rotation`
      and bare metal's
      `tests/test_site_trust.py::test_a_rotation_through_the_routes_moves_responses_and_callbacks`.
      A VM administrator's had no application-level test, so
      `domains/vms/storefront/tests/integration/test_administrator_subjects.py` adds three:
      an administrator begins a rotation through its route (the replacement primary, the
      old in overlap, both admitted, subject and role unchanged); a retirement naming an
      unapplied rotation refused 409, the bindings unchanged; configuration naming only
      the old or only the new principal during the overlap refuses the restart ("does
      not cover durable active identities"), and naming both starts it. A service peer's
      stale configuration is core's library-integration
      `tests/integration/test_service_peers.py::test_seeding_after_a_rotation_keeps_the_durable_principals`.
      Passed.
- [x] 9.5 Write the operator handbook's upgrade note, a new `docs/operator-handbook.md`
      "## Upgrading from marketplace 0.5.0": the retired `ARKHAI_IDENTITY_CREDENTIAL` for
      a storefront or provisioning service run by hand (D10), API credits' retired
      `[identity.admin_principals]` and its new form (D9), and the refusal of a VM
      configuration naming one principal under two subjects (D9); and the `identity` field
      in `openspec/specs/storefront-publication/configuration.md`, "System status" (D4).
      Verify with `make check-doc-citations CHANGE=administer-a-storefront-as-an-operator`.
      Done: the handbook's new last section states the three refusals with what to
      change (the file and the setting naming it per service; the subject form, with a
      before-and-after example; removing a principal from the subject it does not belong
      to), that each refuses startup and is an outage under `Recreate` until fixed, and
      the new warning and status entry, linking "System status". "System status" gains a
      paragraph on `identity.inactive_configured`: its entries and causes, the durable
      subjects it covers, that it never stops startup, its empty list, and that
      `/health` never carries it. `make check-doc-citations`: passed.
- [x] 9.6 Take no second version bump: section 3.6's minor bump of each storefront covers
      this section's configuration change too, API credits' retired key included, as
      `make check-version-bumps` holds one bump per change; verify it passes.
      Done: no bump taken; `make check-version-bumps` passed.
- [x] 9.7 Verification: the three storefront suites (`make test-domains`), application
      integration, and pre-commit. End-to-end: `e2e_deal`, `e2e_bare_metal_deal` and
      `e2e_credits_deal`, whose administrator calls sign as a configured administrator
      subject distinct from the storefront; none exercises an inactive principal or a
      second administrator, and none is owed.
      Done: `make test` in each: VM unit 1168 and integration 759, bare metal 793, API
      credits 323, all passed; pre-commit ran over sections 8 and 9 together, and they
      are committed one after the other. End-to-end, corrected: `e2e_deal` and
      `e2e_bare_metal_deal`'s administrator calls sign as an `operator` subject distinct
      from the storefront, while `e2e_credits_deal`'s sign as the storefront's own
      principal, now its `[identity.administrators.storefront]` subject, so that lane is
      evidence its profile's new form starts and admits; none exercises an inactive
      principal or a second administrator, and none is owed.

## 10. The canonical client reads the status's `identity`

Delivers D11's typed field. Touches `core/storefront-client`.

- [x] 10.1 `HealthResponse.from_dict` in
      `core/storefront-client/src/storefront_client/models.py` reads `identity`: absent,
      `None`; present, an object whose `inactive_configured` is a list of entries, each
      with an authority, a subject, a principal and a cause of `never_bound` or
      `not_active`; anything else, `null` included, refused as a malformed status naming
      the field (22 F3). Verify by unit tests in
      `core/storefront-client/tests/test_health_response.py`:
      absent, `null`, a non-object, a non-list, an entry missing each field, an unknown
      cause, and a well-formed list, empty and not.
      Done: `HealthResponse.identity` is an `IdentityReport` of frozen
      `InactiveConfiguredPrincipal` entries (the principal a typed `Identity`), `None`
      only when the key is absent; a present value in any other form raises a
      `ValueError`, "the status's identity field is malformed: …", naming the offending
      path. The client's `get_system_status`, async and sync, now reads the status
      through `_strict`, as its other strict responses are read, so the refusal reaches
      a caller as `StorefrontClientError("storefront response broke its contract: …")`.
      Unit, `tests/test_health_response.py`: absent; a well-formed list, empty and of two
      entries; 14 malformed forms (`null`, a string, a list, `inactive_configured`
      missing, `null` or an object, an entry not an object, each of the four fields
      missing, a mistyped authority, a malformed principal, an unknown cause), each
      asserting the exact message and its path; passed. Unit, `tests/test_system_status.py`,
      through the signing transports of `tests/storefront_double.py`: the async and sync
      status reads refuse a malformed report as `StorefrontClientError`, and read a
      well-formed one; passed. Outside the plan:
      a contract fixture, `storefront_client/fixtures/system_status.py`
      (`build_inactive_configured_entry`, `build_identity_report`,
      `validate_identity_report`), which the client's tests build from and
      `core/storefront/tests/unit/test_system_models.py` validates the producer's
      serialized report with, every `InactiveCause` among it, beside a test that the
      producer's `InactiveCause` and the client's `INACTIVE_CAUSES` name the same set; the
      validator requires the fields the client reads and ignores any other, as the client
      does; and, as the field now leaves `extra`,
      the three storefronts' `test_administrator_subjects.py` read `status.identity`,
      and pass against the rebuilt wheel. Since those tests and `core/storefront`'s need
      0.32.0, `core/storefront` and the three storefronts raise their lower bound on the
      client to `>=0.32.0` here, which is section 12.6's client half for the compute
      storefronts; pre-commit's `make lock` relocked their four locks, and `make
      check-locks` passed.
- [x] 10.2 Bump `core/storefront-client`'s version once (minor), and verify with `make
      check-version-bumps`.
      Done: no further bump; section 1.3 took the change's one minor bump of the client,
      to 0.32.0, which this field rides. `make check-version-bumps`: passed.
- [x] 10.3 Verification: the storefront client's suite (`make test-core`), unit level, and
      pre-commit. End-to-end: none; section 12's `status` is its only reader.
      Done: `make test` in `core/storefront-client`, 140 passed (the project's own
      target rather than the `make test-core` aggregate, which pre-commit's `make test`
      runs); `core/storefront`'s `tests/unit/test_system_models.py`, 8 passed; the three
      storefronts' `test_administrator_subjects.py` (application integration), 8, 5 and 3
      passed; pre-commit passed. End-to-end: confirmed none; none is owed.

## 11. `core_storefront`'s administrator resolution and key creation

Delivers D1's resolution, its seller signer, D3's `[Administrator.credential]` declaration
and D6's key creation, shared by both compute CLIs. Touches `core/storefront`.

- [x] 11.1 Add `core/storefront/src/core_storefront/administrator_signing.py`, beside
      `identity_config.py`: a typed `[Administrator.credential]` declaration (`provider`,
      `locator`), loaded through `market_identity.credentials.default_credential_registry()`
      (D2); the administrator signer, the operator's credential when one is configured,
      else the storefront's own from `credential_file`, its expected publishers always
      `[Identity.principal]`; and the seller signer, always the storefront's own, refusing
      before anything is sent when an operator credential is configured, naming the command
      and that it runs in the storefront's pod (D1, D5). Errors name the reference's
      fingerprint, never the secret. Verify by unit tests in `core/storefront/tests/unit/`:
      each provider resolves; with no operator credential both signers are the
      storefront's; with one, the administrator signer is the operator's and its expected
      publisher the storefront's principal; the seller signer refuses naming the command.
      Done: `AdministratorConfig` (`credential: CredentialReference | None`, closed),
      read by `administrator_config(raw)`, which refuses a malformed section as
      `AdministratorSigningError` naming `[Administrator]`; `administrator_signing(identity,
      administrator, *, registry=None)` returns the signer, the expected publishers (always
      `[Identity.principal]`) and the operator reference it used, if any;
      `seller_signer(identity, administrator, *, command)`; and `operator_signer(reference,
      *, registry=None)`, the one loader, which section 11.2 reads a new key back through.
      An operator credential is an Ed25519 key (`ADMINISTRATOR_SCHEME`), the scheme
      section 11.2 generates, since a reference names no scheme. The loaded secret is
      read as `load_credential_file` reads one, stripped of surrounding whitespace, and
      the scheme's refusal is dropped rather than chained, as there. Errors name
      `[Administrator.credential]` and the reference's fingerprint.
      Unit, `tests/unit/test_administrator_signing.py`: each of the three providers
      resolves to the operator's signer expecting the storefront's principal; with no
      operator credential both signers are the storefront's; the seller signer refuses
      in operator mode naming the command, the pod and the fingerprint, not the locator;
      a missing credential and one that is no key are refused by fingerprint, without
      the secret; the section is read, and four malformed forms refused; passed. The
      keyring is `tests/keyring_provider.py`'s `DictionaryKeyring`, registered in the
      registry the resolution is given, the seam it takes: the kit ships no keyring
      double, so it answers as the kit's provider does, refusing a missing entry, an
      existing one at generation and any scheme but Ed25519 as `CredentialProviderError`,
      and is hand-written because it holds state between calls.
- [x] 11.2 Add `core/storefront/src/core_storefront/administrator_key.py`: create an Ed25519
      key exclusively through `secret_file.v1` or `keyring.v1`, refuse `environment.v1`
      before generating anything as read-only, refuse an existing secret, and return the
      principal and the administrator entry to pin, nothing secret (D6). Verify by unit
      tests: a file created owner-only and a keyring entry created through the kit's
      keyring double; an existing file refused untouched; `environment.v1` refused with
      nothing generated; the output carries no private material.
      Done: `parse_credential_reference("<provider>:<locator>")`;
      `create_administrator_key(reference, *, registry=None)` generates through the
      registry, whose providers refuse before generating anything: `environment.v1` as
      read-only, the file and keyring providers an existing secret. It then reads the
      principal back through `operator_signer`, and returns a `CreatedAdministratorKey`
      of the reference and the principal, whose `administrator_entry` is the
      `{"principals": [...]}` entry to pin. Errors are `AdministratorKeyError`. Unit,
      `tests/unit/test_administrator_key.py`: a file created `0600` whose principal the
      signer loads, with no secret in the result or its entry; a keyring entry created
      through `DictionaryKeyring`; an existing file and an existing keyring entry each
      refused, unchanged, naming the fingerprint; `environment.v1` refused through the
      kit's own environment provider, naming the provider as read-only and the
      fingerprint; three malformed references refused; passed.
- [x] 11.3 Verification: the `core/storefront` suite (`make test-core`), unit level, and
      pre-commit. End-to-end: none; section 12's CLIs compose it.
      Done: `make test` in `core/storefront` (the project's own target rather than the
      `make test-core` aggregate, which pre-commit's `make test` runs), 293 passed; pre-commit passed. End-to-end:
      confirmed none; none is owed.

## 12. The VM and bare-metal CLIs administer as an operator

Delivers `storefront-publication`'s "A compute storefront's administrator commands sign with
an operator's credential" on both CLIs (D1, D3, D5, D6, D11). Touches the VM and bare-metal
storefront packages and the `Makefile`.

- [x] 12.1 VM CLI: `domains/vms/storefront/src/market_storefront/cli_common.py`'s
      `admin_client`, `groups/deals.py` and `groups/pool_overrides.py` build from section
      11.1's administrator signer; `cli_publish.py`'s seller client (close-all),
      `groups/escrow.py`'s `_seller_client` (`claim`, `refund`) and `groups/contact.py`
      (`redeliver`) from its seller signer; `utils/config.py`'s declaration gains the
      client-only `[Administrator]` section, which `values_schema.py` leaves out of the
      chart's schema; new `status` and `administrator create-key --reference
      <provider>:<locator>` commands.
      Done: `utils/config.py` reads `[Administrator]`
      (`get_administrator_config`, its keys in any case through `core_storefront`'s
      `administrator_config`, which lowers them, tested in both spellings) and gives `resolve_administrator_signing`,
      `resolve_seller_signer(command)` and `refuse_seller_command_in_operator_mode`;
      `cli_common` builds `admin_client` from the administrator signing and a new
      `seller_client(base_url, *, command)` from the seller signer, a refusal exiting 2
      with its message; `cli_publish._seller_client` and `groups/escrow._seller_client`
      stay the command modules' factories, over `seller_client`, so their unit tests'
      seams are unchanged. `groups/contact.py`'s `redeliver` command refuses operator
      mode first, before its factory `_contact_exchange` opens the database, and then
      signs as before: resolving the
      storefront's signer first would have put a missing identity ahead of the
      address-book refusal `test_contact.py` holds, so the refusal is
      `core_storefront`'s `refuse_seller_command`, split out of `seller_signer` for a
      command that does other work before it signs (outside section 11's plan, in
      `core/storefront`). The command names the refusals carry are the full forms:
      `market-storefront publish --abort-all` (D5's VM close-all is that flag),
      `escrow claim`, `escrow refund` and `settlement contact redeliver`, the group's
      real path. `values_schema.py` refuses `administrator` beside `disputecredential`.
      New `cli_administrator.py` holds `status`, whose client comes from its own
      factory `status_client`, and the `administrator` group's `create-key`; `status`
      prints `{status, paused, checks, identity}` as JSON, `identity` `null` with the
      not-reported line on stderr. What both CLIs print is `core_storefront`'s new
      `administrator_output.py` (`status_document`, `created_key_document`,
      `NOT_REPORTED`, `PIN_THE_PRINCIPAL`), outside section 11's plan, so the two
      cannot drift. It reads the status through a `SystemStatus` protocol, as
      `core/storefront` takes the client as a development dependency alone;
      `core/storefront/tests/unit/test_administrator_output.py` is the client
      model's fit to it, built from its contract fixture.
- [x] 12.2 Bare-metal CLI:
      `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/admin_cli.py`'s
      `storefront_admin_client` and `storefront_seller_client` on section 11.1's two
      signers, used by `pool_override_cli.py`, `deals_cli.py`, `publication_cli.py` and
      `cli.py` (`publish --abort-all` and `redeliver-introduction` on the seller signer);
      `config.py`'s declaration gains the client-only `[Administrator]` section, left out
      by `values_schema.py`; the same `status` and `administrator create-key` commands.
      Done: `BareMetalStorefrontSettings.administrator` (`AdministratorConfig`, read in
      any case) with `identity_config()`, `administrator_signing()`,
      `seller_signer(command)` and `refuse_seller_command(command)`; `admin_cli`'s
      `storefront_admin_client` and `storefront_seller_client(url, *, command)` sign
      through them. `admin_cli`'s imports, which it deferred so the CLI's help would
      load no client or configuration stack, are now at module level: `cli.py`
      already imports `.config` at module level, so nothing was deferred, and the
      comments claiming it were false. `publication_cli.close_all_open_listings` and
      `redeliver-introduction` (refusing before the runtime is composed) name
      `bare-metal-storefront publish --abort-all` and `bare-metal-storefront
      redeliver-introduction`. New `administrator_cli.py` mirrors the VM's.
      `values_schema.py` refuses `administrator`, its docstring
      saying why, and `tests/test_values_schema.py`'s closed-document test now names
      both refused settings.
- [x] 12.3 Regenerate the values-schema definitions (`make helm-values-schema`), and add
      `administrator-key` to the `Makefile`, running `administrator create-key
      --reference $(REFERENCE)` and refusing without `REFERENCE`. Verify the committed
      definitions' tests pass, a chart render test in
      `helm/charts/storefront/tests/test_render.py` and
      `helm/charts/bare-metal-storefront/tests/test_render.py` refuses values stating
      `Administrator`, and `make administrator-key` run bare changes nothing and names
      `REFERENCE`.
      Done: `make helm-values-schema` rewrote the three committed definitions
      (`helm/charts/storefront`, `helm/charts/bare-metal-storefront`, and the umbrella's
      `helm/values.schema.json`), and each storefront's values-schema tests pass
      against them. `administrator-key` runs the VM CLI's `administrator create-key` in
      its environment (`uv run --frozen --no-sync`, as `helm-values-schema` does); run
      bare it exits 2 naming `REFERENCE` and runs nothing, and with a fresh
      `secret_file.v1` path it created a `0600` key and printed its principal and
      entry. Each chart's `test_render.py` gains
      `test_an_operators_administrator_credential_is_refused_in_any_spelling`, three
      spellings refused; `make test-deployment-packaging` ran them.
- [x] 12.4 Verify by application-integration tests running each CLI against an in-process
      storefront in `domains/vms/storefront/tests/integration/` and
      `domains/bare_metal/storefront/tests/integration/`, one per scenario of the
      requirement: an operator key pinned under its own subject administers; one not
      pinned gets `403`; a configuration naming another storefront's principal gets `421
      audience_mismatch`; in-pod use with no `[Administrator]` is unchanged; each seller
      command of D5's table refuses in operator mode before any request, naming its in-pod
      form; `administrator create-key` generates into a file, refuses an existing one and
      refuses `environment.v1`; `status` lists an inactive principal, prints that a
      storefront omitting `identity` does not report inactive principals, and exits with an
      error naming the field for a malformed one.
      Done: `tests/integration/test_operator_cli.py` in each storefront, application
      integration: the real app with its lifespan served on a loopback port
      (`tests/loopback.py`), and the CLI run through `CliRunner`, reading the
      operator's configuration (the VM's through its settings object, which in one
      process it shares with the server, read by the server at startup; bare metal's
      from an operator `storefront.toml` under its own `XDG_CONFIG_HOME`). Each: a key
      pinned under its own subject runs `pool-override list` and `status`; an unpinned
      one exits 1 with the `403`; another storefront's principal gets `HTTP 421`, whose
      answer, signed by the storefront reached rather than the one pinned, the CLI
      refuses as `wrong_principal`, so the `audience_mismatch` code is the storefront's
      to send and not the CLI's to read, and no test reads it here; in-pod with no
      `[Administrator]` signs as the storefront and is admitted; a missing key file is
      refused, exit 2, naming `[Administrator.credential]` and the reference's
      fingerprint, not the path; each seller command (VM four, bare metal two) exits 2
      naming its in-pod form and the pod, against a URL nothing listens at, so no
      request was sent, and the VM's re-delivery, with no database client held,
      creates no database; `create-key` generates a file, refuses it again unchanged,
      and refuses `environment.v1` as read-only; `status` lists a
      `never_bound` principal (the VM's an administrator's, bare metal's a service
      peer's, as its administrators are configuration alone). The 421 case runs
      `status`, a read, so it does not show the scenario's "nothing is changed". VM 12,
      bare metal 10, passed. The omitted and malformed `identity` are unit tests,
      `tests/unit/cli/test_status_command.py` and bare metal's
      `tests/unit/test_status_command.py`, through `status_client`, the command module's
      factory: the storefront in process always sends the field, well formed, so a
      storefront built before it and a broken one are doubled there; 3 each, passed.
      The malformed case shows the command reporting the client's contract refusal,
      raised as `_strict` raises it from the model's own error; the client's refusing
      it is section 10's client tests. Bare metal's is under `tests/unit/`, beside
      its other unit test, not the flat `tests/` root its older suites keep.
- [x] 12.5 Documents: `docs/operator-handbook.md`, a new "## Administering a storefront from
      an operator's machine" giving the procedure (`make administrator-key`, pinning the
      principal under a subject of its own, `status` to verify, one configuration directory
      per storefront selected by `XDG_CONFIG_HOME`, the seller commands that stay in the
      pod, reading an inactive principal); and
      `openspec/specs/storefront-publication/configuration.md`'s bare-metal CLI paragraph
      rewritten for both CLIs, with the operator's `$XDG_CONFIG_HOME/arkhai/storefront.toml`
      and its `[Administrator.credential]`. Verify each documented command runs as written
      against a local stack, and `make check-doc-citations
      CHANGE=administer-a-storefront-as-an-operator`.
      Done: the handbook's new section sits before "Injected time": the values for
      each chart, that only a VM storefront's administrators report `never_bound`
      while a bare-metal one admits a configured principal, and that the loader's
      `STOREFRONT_*` variables override the selected directory. `configuration.md`'s
      bare-metal paragraph keeps `pool-override` and `publish`, and both CLIs' signing,
      seller commands, `status` and `create-key` are a new section, "Administering from
      an operator's machine", which the handbook links and which links it back.
      `make check-doc-citations` passed. Not done: running each documented command against a local stack. The
      commands are the ones the application integration tests above run, against the
      real app over HTTP, and `make administrator-key` ran as written; the
      `kubectl exec` form and `XDG_CONFIG_HOME` selection were not run.
- [x] 12.6 Raise both storefronts' lower bounds on `core/storefront` and
      `core/storefront-client`, relock, and verify with `make check-locks` and `make
      check-version-bumps` (their bumps are section 3.6's).
      Done: nothing further to raise. The storefronts' bound on `core/storefront` is
      `>=0.22.0` since section 3, the change's one bump, which carries section 11's
      modules; section 10 raised their bound on the client to `>=0.32.0`. `make
      check-locks` and `make check-version-bumps` passed.
- [x] 12.7 Verification: the VM and bare-metal storefront suites (`make test-domains`),
      application integration, `make test-deployment-packaging`, and pre-commit.
      End-to-end: none exercises the operator CLI; the VM and bare-metal lanes' administrator
      calls sign through the typed client as a distinct administrator subject, which the
      CLI's resolution composes. None is owed.
      Done: `make test` in the VM storefront, unit 1171 passed (1 skipped) and
      integration 771 passed; in the bare-metal storefront, 806 passed; `make
      test-deployment-packaging`, 1545 passed and both charts' render checks, the new
      refusal tests among them; `make test` in `core/storefront`, 298 passed, the unit
      tests of the split-out `refuse_seller_command` and of `administrator_output`
      among them; pre-commit passed. End-to-end: confirmed none exercises the operator
      CLI; none is owed.

- [x] 12.8 Round-2 triage fixes (reviews/36-implementation.triage.md,
      reviews/38-implementation-owner.triage.md), outside the plan, on the owner's
      dispositions.
      36 F1, the operator key's scheme: `AdministratorConfig` gains `scheme`
      (`IdentityScheme`), required beside `credential` and refused without it, as is a
      scheme without a credential; `operator_signer(reference, scheme)` builds the
      signer in it, and `administrator_signing` refuses rather than signs as the
      storefront if a credential somehow arrives without one. `ADMINISTRATOR_SCHEME`
      became `GENERATED_ADMINISTRATOR_SCHEME`, the scheme `create-key` generates and
      `PIN_THE_PRINCIPAL` names. This supersedes 11.1's note that an operator credential
      is an Ed25519 key. D3, the delta (new scenario "An operator's EIP-191 key
      administers"), the configuration companion and the handbook's step 3 state it.
      36 F2, the whole status: the canonical client's `HealthResponse.to_dict()`, the
      inverse of `from_dict`, gives back every key the storefront sent (`reported`, the
      keys read), a `null` and the `extra` keys among them, and no default for a key it
      omitted; `status_document` prints it, `identity` `null` when omitted. This
      supersedes 12.4's four-field document. D11, the delta (new scenario "An operator
      reads the whole status"), the companion and the handbook's step 4 state it.
      38 O1, `make administrator-key` removed from the `Makefile`: the handbook's step 1
      runs `market-storefront administrator create-key` from the installed CLI; D6, the
      delta's scenario "An operator generates a key", the proposal, the companion and
      the index row no longer name the target. This supersedes 12.3's and 12.5's notes
      that added and ran it.
      Evidence: `core/storefront-client` 145 passed (unit, the round trip of a sent
      `null`, an omitted key and an `extra` key); `core/storefront` 306 passed (unit:
      the EIP-191 signer, a key not of the stated scheme refused without its secret,
      each malformed `[Administrator]`, the fail-closed signer, the whole printed
      status); bare-metal storefront 807 passed, VM storefront unit 1171 passed (1
      skipped) and integration 772 passed, before the check's revisions below, then
      both CLIs' operator suites again, VM 128 and bare metal 28, application
      integration (an EIP-191 operator administers through each real app over HTTP;
      `status` prints `lifecycle` and `time`, and bare metal's own `principal` and
      `sites`). `change-workflow run test-before --at 773aa3b96`: the client's,
      `administrator_output`'s and `administrator_signing`'s new tests and both CLIs'
      operator suites fail there, the operator suites' existing cases too, since
      that commit refuses the `scheme` key they now state. `change-workflow run
      pre-commit`: after-functional-change passed; pre-commit-functional passed
      (`check-packaging` passed, `make test` passed in 775 s); pre-commit passed.
      A fresh-context check of the diff found `to_dict` printing defaults the
      storefront never sent and dropping a typed field sent as `null` (fixed with
      `reported`), stale wording in `design.md`'s goals, the proposal and the
      companion (fixed), and nits: the signer falling back to the storefront on a
      credential with no scheme, the hardcoded scheme in `PIN_THE_PRINCIPAL`,
      pydantic's "Value error" prefix, a test type hint, the tests' scenario names,
      and the handbook not saying where the CLI comes from (all fixed).

## 13. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts from
`openspec/README.md#this-repositorys-closeout-parts` after campaign index currency.

- [ ] 13.1 **Comment hygiene.** Run `make check-comment-hygiene` over the change's diff and
      resolve every match.
- [ ] 13.2 **Import placement.** Confirm every import the change added is at module top, or
      carries its recorded reason; one that should move returns the change to
      implementation.
- [ ] 13.3 **Documentation compliance.** Re-check D1–D11 against `openspec/README.md`'s
      placement rules, and the documents sections 7, 9 and 12 wrote against the code they
      describe.
- [ ] 13.4 **Narrative compression.** Compress completed-task notes to final behaviour,
      material evidence, deferred work and destinations, moving durable rationale into
      `design.md` first.
- [ ] 13.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, "Goal 9 — Let buyers
      request compute and be introduced to sellers who can supply it", the unowned row
      "Sellers and their administrators authenticated by account …" gains D9's three-step
      path (a list of subjects, this change; a subject matched by its account,
      `authorize-administrators-by-account`; a role an issuer is trusted to state, the role
      and enterprise goal); record it in the design-promotion record.
- [ ] 13.6 **Campaign index currency.** Update this change's row in
      `openspec/changes/README.md`; confirm the gap row the design added (the
      administrator's missing operations for the seller's acts, D5) against what landed;
      note on `check-storefront-environment-reads`' row that its "Signing material"
      question is answered and its design reverifies; then `make check-change-index`.
- [ ] 13.7 **Packaging.** Run `make check-packaging` and resolve every failure (one needing a
      code or lock change returns the change to implementation), then `make
      check-architecture-change CHANGE=administer-a-storefront-as-an-operator`; the change
      touches no `.agents/`, `.claude/` or `.codex/` path, so `make check-agent-skills` is
      not owed.
- [ ] 13.8 **End-to-end pipeline.** Record the run the latest passing validation gathered,
      its result, and the scenarios that exercise this change (`storefront`, `registry`,
      `provisioning`, `e2e_deal`, `e2e_bare_metal_deal`, `e2e_credits_deal`), or a run that
      could not be made as unrun, naming its cause and the change that owns it.
- [ ] 13.9 **Promotion.** Write `openspec/specs/storefront-publication/architecture.md`,
      "Role and service-peer identity", rewriting its sentences giving durable state every
      administrator's authorization and dual proof every administrator's rotation (D9);
      confirm the documents sections 7, 9 and 12 wrote against the proposal's "Knowledge to
      promote"; complete the design-promotion record. The specs
      (`openspec/specs/storefront-publication/spec.md`,
      `openspec/specs/marketplace-identity/spec.md`) are written by the archive; neither
      capability has an `index.md`, so `make check-spec-index
      CHANGE=administer-a-storefront-as-an-operator` checks nothing new.
- [ ] 13.10 **Guidance placement.** Confirm `AGENTS.md`'s shrunk exception row and
      `docs/guidance/repository/service-configuration.md` hold only rules, and run `make
      check-guidance`.
- [ ] 13.11 **Documentation citations.** Run `make check-doc-citations
      CHANGE=administer-a-storefront-as-an-operator` and resolve every match.
- [ ] 13.12 **Archival.** Last: `change-workflow openspec archive
      administer-a-storefront-as-an-operator -y`, without `--skip-specs`, merging both
      deltas into `openspec/specs/`; point the index row at the archived directory and run
      `openspec validate --specs --strict`.
