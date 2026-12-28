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
      `ValueError`) naming the path and `<scheme>:<identifier>`, never the content, and
      reads `read_text(encoding="utf-8").strip()`, as the registry did. Unit
      (`kit/identity/tests/unit/test_credential_file.py`): both schemes with a trailing
      newline; another key's, a missing, an empty, an unreadable, a non-UTF-8 and a
      wrong-scheme file refused; no refusal holds the credential. Passed.
- [x] 1.2 Add to the same module the startup check that refuses when
      `ARKHAI_IDENTITY_CREDENTIAL` is set in the process environment, naming
      `credential_file` as the setting that replaced it (D10; the scenario "The retired
      variable is still set"). Verify by unit tests in the same file: set, the check
      refuses naming `credential_file` and not the value; unset, it passes.
      Done: `refuse_retired_credential_variable(environ=None)` refuses the variable set,
      even empty, naming `credential_file` and not the value. Unit, same file. Passed.
- [x] 1.3 Bump `kit/identity`'s version once for the change, as a minor before 1.0.0
      (`docs/guidance/repository/package-versions.md`, "Before 1.0.0"), and verify with
      `make check-version-bumps`.
      Done: 0.8.0 → 0.9.0. Every project in the closure of exact pins from `kit/identity`
      took one bump, 29 packages (design, "Implementation notes"): minor for
      `core/storefront` (0.22.0), the VM (0.33.0), bare-metal (0.34.0) and API-credit
      (0.25.0) storefronts, provisioning (0.31.0) and `core/storefront-client` (0.32.0),
      so later sections take no second bump; patch elsewhere; `core/registry` in 5.2.
      `make lock` relocked every project. `make check-version-bumps`, `make check-locks`
      and `make check-release-versions` passed.
- [x] 1.4 Verification: the `kit/identity` unit suite (`make test-kits`), unit level, and
      `change-workflow run pre-commit administer-a-storefront-as-an-operator`.
      End-to-end: none exercises the kit alone; the lanes exercise it once sections 3–7
      compose it.
      Done: `make test` in `kit/identity` and `change-workflow run pre-commit` passed.
      End-to-end: none, as planned.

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
      Done: `IdentityConfig` holds an optional `credential_file`;
      `resolve_storefront_signer(config)` refuses a configuration naming none
      (`Identity.credential_file is required`). Unit
      (`core/storefront/tests/unit/test_identity_config.py`): built from the named file,
      which neither `repr` nor the dump holds; another key's file and no file refused.
      Passed.
- [x] 2.2 Bump `core/storefront`'s version once for the change (minor), and verify with
      `make check-version-bumps`.
      Done in 1.3: 0.21.0 → 0.22.0.
- [x] 2.3 Verification: the `core/storefront` unit suite (`make test-core`), unit level,
      and pre-commit. End-to-end: none alone; section 3's storefronts compose it.
      Done: `make test` in `core/storefront`, and pre-commit with section 3, passed.
      End-to-end: none, as planned.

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
      Done: `[Identity] credential_file`;
      `startup_refusal.refuse_retired_signing_variable` runs first, and the signer
      resolves before the database is opened; every in-pod signer resolves through
      `resolve_marketplace_signer` and reads the same file. Application integration
      (`tests/integration/test_credential_file.py`): started from its file, the signed
      status verifies and neither settings nor log hold the credential; another key's file
      refused with no database client; the variable refused before the database exists;
      in-pod `pool-override list` admitted and verified. Passed.
- [x] 3.2 Bare-metal storefront:
      `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/config.py` drops
      `IDENTITY_CREDENTIAL_ENV` and `identity_credential()` for `credential_file`;
      `runtime.py`, `admin_cli.py` and `settings.toml` follow; its startup refusal
      (`startup_refusal.py`) runs section 1.2's check. Verify by the same four cases in
      `domains/bare_metal/storefront/tests/integration/`.
      Done: `StorefrontIdentitySettings.credential_file`; the refusal runs before any
      configuration is read. Application integration
      (`tests/integration/test_credential_file.py`): the first three cases; the in-pod
      case is `tests/test_pool_override_cli.py`'s
      `test_it_signs_as_the_configured_identity_at_the_configured_url`, signing from the
      file. Passed.
- [x] 3.3 API-credits storefront:
      `domains/apicredits/storefront/src/apicredits_storefront/utils/config.py`, `cli.py`,
      `startup.py` and `settings.toml` take `credential_file`, and its startup runs section
      1.2's check. Verify by the first three cases in
      `domains/apicredits/storefront/tests/integration/` (it has no administrator CLI).
      Done: `[identity] credential_file`; the refusal runs first in
      `_build_api_credit_services`. Application integration
      (`tests/integration/test_credential_file.py`): the three cases, the status read
      through the typed client. Passed (320).
- [x] 3.4 Move every existing test of the three storefronts that sets
      `ARKHAI_IDENTITY_CREDENTIAL` to a credential file in its temporary directory, through
      one fixture per suite, and verify that `rg ARKHAI_IDENTITY_CREDENTIAL domains/` then
      finds only the refusal's own tests and `domains/vms/buyer`'s note that a buyer
      refuses the variable, which is unchanged.
      Done: one credential helper per suite; `rg ARKHAI_IDENTITY_CREDENTIAL domains/` then
      finds the refusals and their tests, `domains/vms/buyer`'s note, and the committed
      configurations' comments, which 7.1 rewrites.
- [x] 3.5 Regenerate the storefronts' values-schema definitions with `make
      helm-values-schema`, so `Identity.credential_file` is in each chart's schema, and
      verify each storefront's committed-definition test passes
      (`market_storefront.values_schema`, `arkhai_bare_metal_storefront.values_schema`).
      Done: `Identity.credential_file` is in the storefront, bare-metal and umbrella
      schemas; both storefronts' `test_values_schema.py` pass. The charts' bump is 6.1's.
- [x] 3.6 Raise each storefront's lower bounds on `kit/identity` and `core/storefront`,
      relock (`make lock`), and bump each storefront package's version once for the change
      (minor; its configuration's meaning changes, `package-versions.md`, "Before
      1.0.0"); verify with `make check-version-bumps` and `make check-locks`.
      Done: the storefronts' bounds on `core/storefront` raised to `>=0.22.0` and
      relocked; their bumps are 1.3's. `make check-version-bumps` and `make check-locks`
      passed.
- [x] 3.7 Verification: the VM storefront, bare-metal storefront and API-credits storefront
      suites (`make test-domains`), unit and application integration, and pre-commit.
      End-to-end: `storefront`, `e2e_deal`, `e2e_bare_metal_deal` and `e2e_credits_deal`
      exercise each storefront starting from its file once section 7 moves the stacks to
      it.
      Done: each storefront's `make test` and pre-commit passed. End-to-end: as planned,
      once section 7 moves the stacks.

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
      the kit's reader, raising the `RuntimeError` its callers catch;
      `identity.refuse_retired_signing_variable` runs in the `refuse-retired-settings`
      startup step; the status's `storefront_auth` uses the startup signer, so the file is
      read once. Unit (`tests/unit/test_config.py`): the signer under both schemes, each
      missing setting named, the kit's refusal raised as `RuntimeError`, the variable
      refused as `RetiredSettingsError`. Application integration
      (`tests/integration/test_credential_file_startup.py`, the composition root in a
      process of its own): started from its file, the administrator's signed health read
      verified; another key's file and the variable each refuse the start without printing
      the credential; all three fail at the round's base. Passed.
- [x] 4.2 Raise its lower bound on `kit/identity`, relock, and bump its version once
      (minor); verify with `make check-version-bumps` and `make check-locks`.
      Done in 1.3: 0.30.1 → 0.31.0, relocked. `make check-version-bumps` and `make
      check-locks` passed.
- [x] 4.3 Verification: the provisioning service's suite (`make test-compute-provisioning`),
      unit and application integration, and pre-commit. End-to-end: `provisioning`,
      `provisioning_security`, and every deal lane (`e2e_deal`, `e2e_bare_metal_deal`),
      once section 7 moves the stacks.
      Done: `make test-provisioning` (unit 756, integration 721) and `make
      test-compute-provisioning` passed; pre-commit, with section 5, passed. End-to-end:
      as planned.

## 5. The registry adopts the kit's reader

Delivers one credential-file form across the repository: the registry's own reader is
replaced by section 1's, its setting `registry_authority_credential_file` unchanged (D10).
Touches `core/registry`.

- [x] 5.1 `core/registry/src/core_registry/main.py` reads its credential through
      `market_identity.credential_file`, and the duplicate reader it held is removed; the
      configuration key and its meaning are unchanged, so no configuration bump is owed.
      Verify by the registry's existing startup tests in `core/registry/tests/`, which
      already cover a matching key and another key, passing unchanged.
      Done: the lifespan builds its signer with `load_credential_file`, refusing a
      mismatched, unreadable or empty file by its path and principal. Differs from the
      plan: no existing test covered another key, so
      `tests/integration/test_authority_credential_file.py` adds it, failing at section
      3's commit. Passed.
- [x] 5.2 Raise its lower bound on `kit/identity`, relock, and bump its version once
      (patch: no interface or configuration change); verify with `make
      check-version-bumps` and `make check-locks`.
      Done: 0.10.0 → 0.10.1; `core/registry` and `core/buyer` relocked. `make
      check-version-bumps` and `make check-locks` passed.
- [x] 5.3 Verification: `make test-registry`, application integration, and pre-commit.
      End-to-end: `registry`, and every lane's publication, which reads the registry's
      signed answers.
      Done: `make test-registry` (unit 421, integration 386) and pre-commit passed.
      End-to-end: as planned.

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
      `/var/run/secrets/arkhai/<storefront|provisioning>-identity/credential` and renders
      that path as `credential_file`. The storefront charts derive it into the rendered
      configuration (`deriveCredentialFile`), keeping a stated same path and refusing
      another, naming both; their environment helpers render only `XDG_CONFIG_HOME`, and
      the migration and check pods mount the file too. The provisioning chart renders
      `identity` itself, its values schema refusing a stated
      `config.identity.credential_file`, and its migration mounts no credential. Versions:
      storefront 0.6.0, bare metal 0.6.0, provisioning 0.3.0, umbrella 0.9.0. Outside the
      plan: the `deployment-state` delta, modifying the two requirements that described
      the credential in the bare-metal chart's environment.
- [x] 6.2 Verify by chart render tests (`docs/guidance/repository/chart-render-tests.md`)
      in `helm/charts/storefront/tests/test_render.py`,
      `helm/charts/bare-metal-storefront/tests/test_render.py` and the provisioning chart's
      cases in `helm/scripts/test-render.sh`: rendered from the existing values, each
      Deployment mounts the Secret's key read-only, its rendered configuration names the
      mounted path, and no container's environment carries the variable; and
      `helm/tests/test_release_topology.py` passes unchanged values.
      Done: the storefront, bare-metal and provisioning charts' `test_render.py`,
      `test-render.sh` and `test_release_topology.py` assert, over the existing values,
      the read-only mounts, the rendered path, the environment `XDG_CONFIG_HOME` alone and
      no manifest naming the variable, and the refusals of a stated path. Passed.
- [x] 6.3 Verification: `make test-deployment-packaging`, and pre-commit. End-to-end: the
      helm kind's scenarios (`contracts`, `e2e_alkahest_escrow_codecs`,
      `e2e_alkahest_trusted_oracle`) run against the charts' deployment, so a service that
      refuses its mounted credential fails them; none exercises the credential itself, and
      none is owed.
      Done: `make test-deployment-packaging`, `make check-version-bumps`, `make
      check-release-versions` and pre-commit passed. End-to-end: as planned.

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
      `provisioning-alice.ed25519` beside `provisioning.eip191`, each named for the role
      it binds; all eight `*.identity.env` deleted; the overlays mount each key at the
      charts' paths, which the seven storefront configurations and three site profiles
      name. Outside the plan: `compose/seller.yml` on the file form, its provisioning
      principals corrected (design, "Implementation notes"). Static configuration tests:
      `make test-release-tooling` (1545), `make test-e2e-unit` (1779) and `make
      test-payments-lane-double` (101) passed; `test_domain_stack_configuration.py` and
      `test_lane_env.py` fail at the round's base.
- [x] 7.2 Bring up each lane's stack locally (`docs/development/VALIDATION_RUNBOOK.md`) and
      verify that every storefront and provisioning service starts from its file and the
      lane's deal scenario passes.
      Done, narrowed: no lane ran whole here (design, "Implementation notes"). Each
      signing service — `bob-storefront`, `alice-storefront`, `provisioning`,
      `alice-provisioning`, `bare-metal-storefront`, `bare-metal-provisioning`,
      `credits-storefront` — started alone under this change's images from its mounted
      file, reaching "Application startup complete". Found:
      `domains/apicredits/compose.yml`'s images carry no `${IMAGE_SUFFIX:-}`, recorded as
      unowned work in the change index.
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
      Done: each named document, and `dev-env/identities/README.md`,
      `chart-render-tests.md` and the seller quickstart's configuration example and
      principal variables; the index's unowned row on the credential as a variable
      removed. The documents name the storefronts, provisioning and the registries
      (design, "Implementation notes"). `rg ARKHAI_IDENTITY_CREDENTIAL` finds the
      refusals, their tests, the absence checks, the documents describing the refusal, the
      buyer's note and env file, and two other changes' records. `make
      check-doc-citations` and `make check-guidance` passed.
- [x] 7.4 Verification: `make test-e2e-unit`, `make test-release-tooling`, the payments
      lane double's suite (`make test-payments-lane-double`), 7.2's local lanes, and
      pre-commit. End-to-end: `storefront`, `registry`, `provisioning`, `e2e_deal`,
      `e2e_bare_metal_deal` and `e2e_credits_deal`: every service of every lane starts from
      its credential file.
      Done: the three suites, 7.2's startup check and pre-commit passed. End-to-end:
      validation's `e2e_deal`, `e2e_bare_metal_deal` and `e2e_credits_deal` are the first
      runs of the stacks whole on the key files, and so the section's deal evidence.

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
      Done: `administrator_trust(administrators, *, section=...)` refuses a subject naming
      none or more than two principals and a principal under two subjects, naming the
      section, the principal and both subjects, every problem in one
      `AdministratorConfigurationError` (a `ValueError`), and returns an
      `AdministratorTrust` (`subjects`, `allows`, `identities`). Unit
      (`tests/unit/test_identity_config.py`). Passed.
- [x] 8.2 `core/storefront/src/core_storefront/identity_authority.py` and
      `service_peers.py` (`seed_service_peers`) report every configured principal that
      durable state does not hold as active, with its authority, subject, principal and
      cause, `never_bound` or `not_active` (D4); the existing refusals of configuration
      dropping a durable primary or an active overlap are unchanged. Verify by
      library-integration tests over the durable authority in `core/storefront/tests/`:
      a second principal under an initialized subject reads `never_bound`; a rotated-out
      principal left in configuration reads `not_active`; an active one is not listed; a
      dropped durable primary still refuses.
      Done: `InactiveConfiguredPrincipal` (`as_status()`),
      `IdentitySubjectStatus.inactive_configured(configured, now=)` and
      `warn_inactive_configured`; `seed_service_peers` and `ServicePeerTrust.seed` return
      the report after the unchanged coverage check, and
      `ServicePeerTrust.inactive_configured(now=)` computes it from memory for the status
      read. Library integration (`tests/integration/test_service_peers.py`,
      `tests/integration/test_identity_authority.py`, real migrated SQLite): `never_bound`
      and `not_active` from seeding and from memory, none during an overlap; the dropped
      primary is the existing
      `test_seeding_after_a_rotation_keeps_the_durable_principals`. Passed.
- [x] 8.3 Core's `HealthResponse` (`core/storefront/src/core_storefront/models/system_models.py`)
      declares `identity` with its `inactive_configured` list as required (D4). Verify by
      unit tests that the model serializes the list, an empty list included, and refuses
      to be built without it.
      Done, differing from the plan: `identity` is required on a new
      `SystemStatusResponse(HealthResponse)`, the status read's model, not on
      `HealthResponse`, which the liveness probes return (design, "Implementation notes");
      `IdentityReportStatus` and `InactiveConfiguredPrincipalStatus` are closed. Unit
      (`tests/unit/test_system_models.py`): empty and one-entry lists serialize; absent,
      `null`, list-less `identity` and an unknown cause refused. Passed.
- [x] 8.4 Verification: the `core/storefront` suite (`make test-core`), unit and library
      integration, and pre-commit. End-to-end: none alone; section 9's storefronts serve
      it.
      Done: `make test` in `core/storefront` (272) and pre-commit, with section 9, passed.
      End-to-end: none, as planned.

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
      Done: `admission.initialize_administrator_identities` checks the whole map first
      (design, "Implementation notes") and returns the administrators' report; the
      lifespan warns for it and the service peers' before serving;
      `admission.inactive_configured_principals(now=)` serves `identity` on the status
      route, whose `VmSystemStatusResponse` extends `SystemStatusResponse`. Application
      integration (`tests/integration/test_administrator_subjects.py`, the real app
      restarted over one database): three administrators admitted; two initialized
      subjects naming one never-bound principal refused naming both; a second principal
      warned, listed `never_bound` and refused 403; a rotated-out principal listed
      `not_active` and refused 403; a removed subject refused 403. The service peer
      asserting another site is the existing
      `tests/integration/test_lifecycle_ends.py::test_a_report_of_a_reservation_outside_any_deal_is_acknowledged_and_records_nothing`.
      Passed.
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
      Done: `BareMetalStorefrontSettings.administrator_trust()` folds through core's
      `administrator_trust`, refusing as `BareMetalConfigurationError`;
      `seed_service_peer_trust` returns the peers' report, which startup logs; the status
      route returns `BareMetalSystemStatusResponse`, `identity` required, as 8.3.
      Application integration (`tests/integration/test_administrator_subjects.py`): three
      subjects admitted and an unlisted principal refused 403; one principal under two
      subjects refused naming both; a key replaced through configuration; a rotation
      naming an administrator refused 409 "not registered"; a never-bound service peer
      warned and listed. All five fail at the round's base. Passed.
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
      Done: `utils/config.resolve_administrators()` reads
      `[identity.administrators.<subject>].principals`, requiring one subject, through
      `administrator_trust(section="[identity.administrators]")`;
      `retired_settings.RENAMED_SETTINGS` refuses `identity.admin_principals` in any layer
      before the database opens; `settings.toml` keeps a commented example, both compose
      profiles name `[identity.administrators.storefront]`, and the status returns
      `{"inactive_configured": []}`. Application integration
      (`tests/integration/test_administrator_subjects.py`): two operators admitted beside
      the storefront's own subject; the retired list refused naming its replacement; one
      principal under two subjects refused. All three fail at the round's base. Passed
      (323). The keys are described in `storefront-publication/configuration.md`'s
      "Administrator subjects".
- [x] 9.4 D5: for each scenario of the renamed party requirement (opens a negotiation as
      a buyer, advances a negotiation, calls a seller route, interrupts a deal, API-credits
      negotiations read unsigned, reads a listing's negotiations), and for the scenarios
      the modified rotation and durability requirements keep unchanged (a VM administrator
      or service peer begins a rotation, a retirement naming another rotation, stale
      configuration during a rotation), name the existing application-integration test
      that proves it in the section's handoff, and add one where none does; no admission
      changes.
      Done, no admission changed. The party requirement's scenarios, in each storefront's
      `tests/integration/test_administrator_reach.py` unless named: opens a negotiation as
      a buyer and calls a seller route, `test_a_party_route_refuses_the_administrator` on
      all three; advances a negotiation,
      `test_an_administrators_advance_is_recorded_as_the_administrators` on VM and API
      credits (bare metal serves no advance route); interrupts a deal, bare metal's
      `tests/integration/test_admin_interrupt.py::test_failure_ends_delivery_and_journals_a_delivery_end_filing`
      and VM's
      `tests/integration/test_lifecycle_admin.py::test_admin_interrupt_obeys_entitlement_and_retries_filing_independently`;
      API-credit negotiations read unsigned,
      `test_negotiation_reads_are_refused_unsigned_and_signed_by_a_buyer`; reads a
      listing's negotiations,
      `test_the_administrator_reads_a_listings_negotiations_through_the_client` on bare
      metal and API credits and VM's
      `tests/integration/test_negotiations_api.py::TestListNegotiations::test_lists_threads`.
      The kept scenarios: a service peer's rotation, VM's
      `tests/integration/test_site_trust.py::test_a_sites_responses_and_callbacks_follow_its_rotation`
      and bare metal's
      `tests/test_site_trust.py::test_a_rotation_through_the_routes_moves_responses_and_callbacks`;
      a service peer's stale configuration, core's
      `tests/integration/test_service_peers.py::test_seeding_after_a_rotation_keeps_the_durable_principals`;
      a VM administrator's rotation, a retirement naming an unapplied rotation, and stale
      configuration during an overlap, three new cases in the VM's
      `tests/integration/test_administrator_subjects.py`. Passed.
- [x] 9.5 Write the operator handbook's upgrade note, a new `docs/operator-handbook.md`
      "## Upgrading from marketplace 0.5.0": the retired `ARKHAI_IDENTITY_CREDENTIAL` for
      a storefront or provisioning service run by hand (D10), API credits' retired
      `[identity.admin_principals]` and its new form (D9), and the refusal of a VM
      configuration naming one principal under two subjects (D9); and the `identity` field
      in `openspec/specs/storefront-publication/configuration.md`, "System status" (D4).
      Verify with `make check-doc-citations CHANGE=administer-a-storefront-as-an-operator`.
      Done: the handbook's last section, the three refusals with what to change and the
      new warning; "System status"'s paragraph on `identity.inactive_configured`. `make
      check-doc-citations` passed.
- [x] 9.6 Take no second version bump: section 3.6's minor bump of each storefront covers
      this section's configuration change too, API credits' retired key included, as
      `make check-version-bumps` holds one bump per change; verify it passes.
      Done: no bump taken; `make check-version-bumps` passed.
- [x] 9.7 Verification: the three storefront suites (`make test-domains`), application
      integration, and pre-commit. End-to-end: `e2e_deal`, `e2e_bare_metal_deal` and
      `e2e_credits_deal`, whose administrator calls sign as a configured administrator
      subject distinct from the storefront; none exercises an inactive principal or a
      second administrator, and none is owed.
      Done: VM unit 1168 and integration 759, bare metal 793, API credits 323, and
      pre-commit passed. End-to-end, corrected: `e2e_deal` and `e2e_bare_metal_deal`'s
      administrator calls sign as an `operator` subject distinct from the storefront, and
      `e2e_credits_deal`'s as the storefront's own principal under
      `[identity.administrators.storefront]`, evidence that the profile's new form starts
      and admits; none exercises an inactive principal or a second administrator, and none
      is owed.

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
      `InactiveConfiguredPrincipal` entries, `None` only when the key is absent, any other
      form a `ValueError` naming the offending path; `get_system_status`, async and sync,
      reads through `_strict`, so the refusal reaches a caller as `StorefrontClientError`.
      Unit: `tests/test_health_response.py` (absent, well-formed, 14 malformed forms),
      `tests/test_system_status.py` (both reads). Outside the plan: the contract fixture
      `storefront_client/fixtures/system_status.py`, which also validates the producer's
      report and holds both cause vocabularies to one set; the compute storefronts' and
      `core/storefront`'s bounds on the client raised to `>=0.32.0`, relocked. Passed.
- [x] 10.2 Bump `core/storefront-client`'s version once (minor), and verify with `make
      check-version-bumps`.
      Done in 1.3: 0.32.0. `make check-version-bumps` passed.
- [x] 10.3 Verification: the storefront client's suite (`make test-core`), unit level, and
      pre-commit. End-to-end: none; section 12's `status` is its only reader.
      Done: `make test` in `core/storefront-client` (140), `core/storefront`'s
      `tests/unit/test_system_models.py`, the three storefronts'
      `test_administrator_subjects.py`, and pre-commit passed. End-to-end: none, as
      planned.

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
      Done: `AdministratorConfig`, read by `administrator_config(raw)`;
      `administrator_signing(identity, administrator, *, registry=None)`, returning the
      signer, the expected publishers (always `[Identity.principal]`) and the reference
      used; `seller_signer(identity, administrator, *, command)`; `operator_signer`, the
      one loader. Errors are `AdministratorSigningError`, naming
      `[Administrator.credential]` and the fingerprint. Unit
      (`tests/unit/test_administrator_signing.py`): each provider, both signers without an
      operator credential, the seller refusal, a missing and a non-key credential, the
      section's malformed forms; the keyring through `tests/keyring_provider.py`'s
      `DictionaryKeyring`, the kit shipping no double. The scheme is 12.8's. Passed.
- [x] 11.2 Add `core/storefront/src/core_storefront/administrator_key.py`: create an Ed25519
      key exclusively through `secret_file.v1` or `keyring.v1`, refuse `environment.v1`
      before generating anything as read-only, refuse an existing secret, and return the
      principal and the administrator entry to pin, nothing secret (D6). Verify by unit
      tests: a file created owner-only and a keyring entry created through the kit's
      keyring double; an existing file refused untouched; `environment.v1` refused with
      nothing generated; the output carries no private material.
      Done: `parse_credential_reference` and `create_administrator_key(reference, *,
      registry=None)`, returning a `CreatedAdministratorKey` whose `administrator_entry`
      is the entry to pin; errors are `AdministratorKeyError`. Unit
      (`tests/unit/test_administrator_key.py`): a `0600` file and a keyring entry created,
      an existing file and entry refused unchanged, `environment.v1` refused as read-only,
      malformed references refused, no secret in the output. Passed.
- [x] 11.3 Verification: the `core/storefront` suite (`make test-core`), unit level, and
      pre-commit. End-to-end: none; section 12's CLIs compose it.
      Done: `make test` in `core/storefront` (293) and pre-commit passed. End-to-end:
      none, as planned.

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
      Done: `utils/config.py` reads `[Administrator]` in any case and gives
      `resolve_administrator_signing`, `resolve_seller_signer(command)` and
      `refuse_seller_command_in_operator_mode`; `cli_common` builds `admin_client` and
      `seller_client(base_url, *, command)`, a refusal exiting 2; `settlement contact
      redeliver` refuses before it opens the database, through `core_storefront`'s
      split-out `refuse_seller_command` (design, "Implementation notes");
      `values_schema.py` refuses `administrator`; `cli_administrator.py` holds `status`
      and `administrator create-key`, printing through
      `core_storefront.administrator_output`.
- [x] 12.2 Bare-metal CLI:
      `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/admin_cli.py`'s
      `storefront_admin_client` and `storefront_seller_client` on section 11.1's two
      signers, used by `pool_override_cli.py`, `deals_cli.py`, `publication_cli.py` and
      `cli.py` (`publish --abort-all` and `redeliver-introduction` on the seller signer);
      `config.py`'s declaration gains the client-only `[Administrator]` section, left out
      by `values_schema.py`; the same `status` and `administrator create-key` commands.
      Done: `BareMetalStorefrontSettings.administrator` with `administrator_signing()`,
      `seller_signer(command)` and `refuse_seller_command(command)`; `admin_cli`'s
      `storefront_admin_client` and `storefront_seller_client(url, *, command)` on them,
      its imports moved to module level, since the comments giving a reason to defer them
      were false; `publish --abort-all` and `redeliver-introduction` refuse in operator
      mode; `administrator_cli.py` mirrors the VM's; `values_schema.py` refuses
      `administrator`.
- [x] 12.3 Regenerate the values-schema definitions (`make helm-values-schema`), and add
      `administrator-key` to the `Makefile`, running `administrator create-key
      --reference $(REFERENCE)` and refusing without `REFERENCE`. Verify the committed
      definitions' tests pass, a chart render test in
      `helm/charts/storefront/tests/test_render.py` and
      `helm/charts/bare-metal-storefront/tests/test_render.py` refuses values stating
      `Administrator`, and `make administrator-key` run bare changes nothing and names
      `REFERENCE`.
      Done: `make helm-values-schema` rewrote the three committed definitions, and each
      storefront's values-schema tests pass; each chart's `test_render.py` refuses
      `Administrator` in three spellings (`make test-deployment-packaging`). The
      `administrator-key` target, added here, is removed by 12.8.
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
      Done: `tests/integration/test_operator_cli.py` in each storefront, the real app with
      its lifespan served on loopback and the CLI through `CliRunner`: a pinned key runs
      `pool-override list` and `status`; an unpinned one exits 1 with the `403`; another
      storefront's principal gets `HTTP 421`, whose answer the CLI refuses as
      `wrong_principal` (design, "Implementation notes"); in-pod use with no
      `[Administrator]` admitted; a missing key file refused, exit 2, by fingerprint; each
      seller command (VM four, bare metal two) exits 2 naming its in-pod form, sending
      nothing; `create-key` generates a file and refuses it again unchanged and
      `environment.v1`; `status` lists a `never_bound` principal. VM 12, bare metal 10,
      passed. The omitted and malformed `identity` are unit tests through `status_client`,
      `tests/unit/cli/test_status_command.py` and bare metal's
      `tests/unit/test_status_command.py`, 3 each, passed.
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
      Done: the handbook's "Administering a storefront from an operator's machine", before
      "Injected time", and `configuration.md`'s "Administering from an operator's
      machine", the bare-metal paragraph pointing to it, linked both ways. `make
      check-doc-citations` passed. Not done: running each documented command against a
      local stack (design, "Implementation notes").
- [x] 12.6 Raise both storefronts' lower bounds on `core/storefront` and
      `core/storefront-client`, relock, and verify with `make check-locks` and `make
      check-version-bumps` (their bumps are section 3.6's).
      Done: nothing further to raise: `core/storefront` `>=0.22.0` since section 3, the
      client `>=0.32.0` since section 10. `make check-locks` and `make
      check-version-bumps` passed.
- [x] 12.7 Verification: the VM and bare-metal storefront suites (`make test-domains`),
      application integration, `make test-deployment-packaging`, and pre-commit.
      End-to-end: none exercises the operator CLI; the VM and bare-metal lanes' administrator
      calls sign through the typed client as a distinct administrator subject, which the
      CLI's resolution composes. None is owed.
      Done: VM unit 1171 and integration 771, bare metal 806, `core/storefront` 298, `make
      test-deployment-packaging` (1545 and both charts' render checks), and pre-commit
      passed. End-to-end: none exercises the operator CLI; none is owed.
- [x] 12.8 Round-2 triage fixes (reviews/36-implementation.triage.md,
      reviews/38-implementation-owner.triage.md), outside the plan, on the owner's
      dispositions. 36 F1: `AdministratorConfig` gains `scheme`, required beside
      `credential` and refused without it, and `operator_signer(reference, scheme)` signs
      in it (D3); `GENERATED_ADMINISTRATOR_SCHEME` is the scheme `create-key` generates;
      this supersedes 11.1's operator key in Ed25519 alone. 36 F2: the canonical client's
      `HealthResponse.to_dict()` gives back every key the storefront sent, a `null` and
      the `extra` keys among them, and `status_document` prints it (D11); this supersedes
      12.4's four-field document. 38 O1: `make administrator-key` removed; the handbook
      runs `market-storefront administrator create-key` from the installed CLI (D6); this
      supersedes 12.3's and 12.5's target. Evidence: `core/storefront-client` 145,
      `core/storefront` 306, bare metal 807, VM unit 1171 and integration 772, then both
      operator suites again (VM 128, bare metal 28: an EIP-191 operator administers
      through each real app, and `status` prints the domains' own fields); the new tests
      fail at `773aa3b96`; pre-commit passed. A fresh-context check's findings were fixed.

## 13. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts from
`openspec/README.md#this-repositorys-closeout-parts` after campaign index currency.

- [x] 13.1 **Comment hygiene.** Run `make check-comment-hygiene` over the change's diff and
      resolve every match.
      Done: `change-workflow check change-names` and `change-workflow check
      task-references` passed, and `make check-comment-hygiene` found no change id, task
      number or change name outside `openspec/`. The comments and docstrings the change
      added, read over its diff from `80125c7c6`, describe the current system; none names
      a change, review or migration. Nothing to rewrite.
- [x] 13.2 **Import placement.** Confirm every import the change added is at module top, or
      carries its recorded reason; one that should move returns the change to
      implementation.
      Done: the only local imports the change added in production code are VM
      `cli_common.py`'s three deferred `.utils.config` imports, each carrying its reason
      (the settings load only for a command that talks to the storefront); bare metal's
      `admin_cli` imports moved to module level (12.2). None needs to move.
- [x] 13.3 **Documentation compliance.** Re-check D1–D11 against `openspec/README.md`'s
      placement rules, and the documents sections 7, 9 and 12 wrote against the code they
      describe.
      Done: D1–D11 checked against the workflow's and `openspec/README.md`'s placement
      tables; each has a permanent home in the design-promotion record, D7 and D8 none.
      The documents sections 7, 9 and 12 wrote describe the code as it stands (the package
      names, the CLIs' exit codes, the chart paths and refusals checked). Wording relative
      to the change reworded: the handbook's upgrade note ("refused it before", "now
      admits", "is now warned"), and `marketplace-identity/configuration.md`'s in-pod
      sentence, which named bare metal's CLI alone where both compute CLIs sign from the
      file.
- [x] 13.4 **Narrative compression.** Compress completed-task notes to final behaviour,
      material evidence, deferred work and destinations, moving durable rationale into
      `design.md` first.
      Done: sections 1–12's notes compressed to final behaviour, evidence, deferrals and
      destinations; what implementation settled beyond the decisions (the status model
      apart from the probes, the map check's place, the seller refusal split, the shared
      output module, the 421 case, the Compose key files and `compose/seller.yml`, D10's
      reach, the bump cascade, and what was not run) moved first to `design.md`,
      "Implementation notes".
- [x] 13.5 **Roadmap currency.** In `docs/development/ROADMAP.md`, "Goal 9 — Let buyers
      request compute and be introduced to sellers who can supply it", the unowned row
      "Sellers and their administrators authenticated by account …" gains D9's three-step
      path (a list of subjects, this change; a subject matched by its account,
      `authorize-administrators-by-account`; a role an issuer is trusted to state, the role
      and enterprise goal); record it in the design-promotion record.
      Done: Goal 9's row "Sellers and their administrators authenticated by account" gains
      the three steps, the first holding today (administrator subjects, linked to
      `storefront-publication/configuration.md`'s "Administrator subjects"), the second
      `authorize-administrators-by-account`'s, linked in its owner cell, the third the
      role and enterprise goal's; recorded in the design-promotion record.
- [x] 13.6 **Campaign index currency.** Update this change's row in
      `openspec/changes/README.md`; confirm the gap row the design added (the
      administrator's missing operations for the seller's acts, D5) against what landed;
      note on `check-storefront-environment-reads`' row that its "Signing material"
      question is answered and its design reverifies; then `make check-change-index`.
      Done: this change's row `in closeout`, its Notes what it delivered, its validation
      and review; its graph line names what it delivers; the D5 gap row names the in-pod
      commands as they landed (`publish --abort-all` on both CLIs, `market-storefront
      escrow claim` and `escrow refund`, `market-storefront settlement contact redeliver`,
      `bare-metal-storefront redeliver-introduction`);
      `check-storefront-environment-reads`' Notes say its "Signing material" question is
      answered and its design reverifies, its status and `Depends on` unchanged; the
      unsuffixed API-credit lane images (7.2) added to the local end-to-end stack
      campaign's unowned work. `make check-change-index` passed.
- [x] 13.7 **Packaging.** Run `make check-packaging` and resolve every failure (one needing a
      code or lock change returns the change to implementation), then `make
      check-architecture-change CHANGE=administer-a-storefront-as-an-operator`; the change
      touches no `.agents/`, `.claude/` or `.codex/` path, so `make check-agent-skills` is
      not owed.
      Done: `change-workflow run pre-archive` at `9fe5d775b` ran `make check-packaging`
      (every check OK) and `make check-architecture-change
      CHANGE=administer-a-storefront-as-an-operator` ("owns no architecture row"), exit 0.
      `make check-agent-skills` not owed: the change touches no `.agents/`, `.claude/` or
      `.codex/` path.
- [x] 13.8 **End-to-end pipeline.** Record the run the latest passing validation gathered,
      its result, and the scenarios that exercise this change (`storefront`, `registry`,
      `provisioning`, `e2e_deal`, `e2e_bare_metal_deal`, `e2e_credits_deal`), or a run that
      could not be made as unrun, naming its cause and the change that owns it.
      Done, from validation 44 (`reviews/44-validation.md`), which passed `cc270e72e`; the
      merged `HEAD` `9fe5d775b` differs from it only in inert paths (the merge of `dev`'s
      `80125c7c6`, guidance and the index), and closeout changes no code, so it describes
      the code this commit carries. Pipeline run 49425184699, `e2e.yml`, conclusion
      success: the VM lane 1258 passed (`storefront`, `registry`, `provisioning`,
      `e2e_deal`), the API-credit lane 4 passed (`e2e_credits_deal`, its administrator now
      a `[identity.administrators.storefront]` subject), the bare-metal lane's job success
      (`e2e_bare_metal_deal`; the record found no pytest count), the native Ansible gate
      19 run, 0 failed; every service of every lane started from its credential file.
      Local passed on tree `1385e426`; Helm passed, 14 scenarios, with no memory measured.
      No scenario exercises the operator CLI, as sections 11 and 12 planned; its
      application integration suites are its evidence. No `Owed by validation:` line in
      the plan.
- [x] 13.9 **Promotion.** Write `openspec/specs/storefront-publication/architecture.md`,
      "Role and service-peer identity", rewriting its sentences giving durable state every
      administrator's authorization and dual proof every administrator's rotation (D9);
      confirm the documents sections 7, 9 and 12 wrote against the proposal's "Knowledge to
      promote"; complete the design-promotion record. The specs
      (`openspec/specs/storefront-publication/spec.md`,
      `openspec/specs/marketplace-identity/spec.md`) are written by the archive; neither
      capability has an `index.md`, so `make check-spec-index
      CHANGE=administer-a-storefront-as-an-operator` checks nothing new.
      Done: `storefront-publication/architecture.md`, "Role and service-peer identity":
      durable subjects scoped to the VM storefront's administrators and the VM and
      bare-metal service peers, a configured inactive principal reported rather than
      refused and why, the bare-metal and API-credit administrators as configuration
      alone, one principal per subject, the operator-signed CLI with its signer resolved
      apart from the principal it addresses and the seller's acts in the pod, and
      rotation's subjects scoped. The documents sections 7, 9 and 12 wrote hold every item
      of the proposal's "Knowledge to promote". `design.md`'s design-promotion record is
      complete. The three deltas, `storefront-publication`, `marketplace-identity` and
      `deployment-state`, are not in the permanent specs and merge at the archive; `make
      check-spec-index CHANGE=administer-a-storefront-as-an-operator` passed (none of the
      three has an `index.md`).
- [x] 13.10 **Guidance placement.** Confirm `AGENTS.md`'s shrunk exception row and
      `docs/guidance/repository/service-configuration.md` hold only rules, and run `make
      check-guidance`.
      Done: the guidance the change wrote is placed by the layer test: `AGENTS.md`'s
      shrunk exception row spans the storefronts, provisioning and the registries, so it
      is the root guidance's; `docs/guidance/repository/service-configuration.md` and
      `chart-render-tests.md` hold the repository's rules spanning those systems;
      `marketplace-identity/configuration.md`'s "The signing credential file" and
      `storefront-publication/configuration.md`'s "Administrator subjects" and
      "Administering from an operator's machine" pertain each to its capability, beside
      its spec. Nothing moved and no placement needs a decision. `change-workflow check
      guidance` and `make check-guidance` passed.
- [x] 13.11 **Documentation citations.** Run `make check-doc-citations
      CHANGE=administer-a-storefront-as-an-operator` and resolve every match.
      Done: `make check-doc-citations CHANGE=administer-a-storefront-as-an-operator`
      passed, and `change-workflow run pre-commit` against the promoted state passed: the
      workflow's default citation check is disabled by the configuration, `make
      check-repository`'s `scripts/check_citations.py` running in its place (passed, with
      the documentation citations, history wording and capability index), and `openspec
      validate administer-a-storefront-as-an-operator --strict` valid.
- [x] 13.12 **Archival.** Last: `change-workflow openspec archive
      administer-a-storefront-as-an-operator -y`, without `--skip-specs`, merging both
      deltas into `openspec/specs/`; point the index row at the archived directory and run
      `openspec validate --specs --strict`.
      Done: `change-workflow openspec archive administer-a-storefront-as-an-operator -y`,
      without `--skip-specs`, the three deltas not being in the permanent specs
      beforehand: `storefront-publication` +2, ~3, one renamed; `marketplace-identity` +1;
      `deployment-state` ~2; each requirement there once, as its delta stated it. Read
      against the code, three texts said less than it and were fixed in the permanent
      specs: "Every storefront admits a list of administrator subjects" names the
      API-credits storefront's lower-case section and its refusal to start with no
      subject, and no longer calls the flat list former; "Storefront authorization
      bindings are durable" states that the report never reaches the unauthenticated
      liveness probes; and `marketplace-identity`'s chart scenario states its values
      without naming a release. The index row links the archived directory. The strict
      validation of every specification, the final `change-workflow run pre-commit`'s: 31
      specifications valid, 0 failed, and every check passed.
