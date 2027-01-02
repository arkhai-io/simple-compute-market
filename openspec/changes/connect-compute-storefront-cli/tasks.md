# Tasks

Sections 1–6 are complete. Section 6a depends on nothing of the provider's, and neither
does section 6b, which qualifies the host's clock proof and writes no code that reads one
(design D16, D17). Sections 7–8c, the `introductions` half, start only once the marketplace
connection service has published its reviewed schema and test vectors, vendored in 7.1 (D4).
Sections 9–10c, the paid half, start only through the gate of 9.1. No section performs a
live provider, account, registry or credential operation, deploys anything but a disposable
local stack or cluster, or cuts a release, and no section runs the full VM lane while the
integrated Webapp validation uses the VM (D15).

Sections 7–13 were replanned against the reviewed design (D1–D18); none of their tasks had
begun. Tasks that left section 11 or 12 are checked there as moved.

Each verification task below names these by their short names:

- **The section checks.** `change-workflow run pre-commit connect-compute-storefront-cli
  --base origin/dev`, its result recorded as it reports it; and, since its last command runs
  the installed workflow launcher under `/bin/sh` and so fails at `citations` alone, `make
  check-repository CHANGE=connect-compute-storefront-cli CHANGE_BASE=origin/dev
  CHANGE_WORKFLOW_PYTHON=<the installed workflow's own interpreter>`, given as a make
  argument and passing all eight checks on the exact tree committed. The failure is recorded
  beside the pass, never hidden, and any other failure is fixed. Strict OpenSpec validation
  is among the first command's checks (D15).
- **The chart proof.** 8c.3's proof, part of Helm validation once it exists, that a
  chart release's storefront reads the installed connection from its mounted Secret, before
  and after the documented rewrite (D15). It replaces the seller-stack evidence, whose stack
  the merge of `dev` retired; completed sections' notes record that evidence as it was run.

A package a section changes is bumped at most once against the branch the change lands on
([`versioning.md`, "One bump per unit of work"](../../../docs/guidance/engineering/versioning.md#one-bump-per-unit-of-work)),
and relocked with `make lock`.

## 1. The registry's write-key check

Delivers `POST /api/v1/write-access/check`, which judges a presented write key in both
write-key modes and writes nothing (D3; `registry-discovery`, "A write key is checked
without a write"). Touches `core/registry` only.

- [x] 1.1 Extract the write rule's judgement of a presented key into one helper in
  `core/registry/src/core_registry/api/admission.py`: unknown or revoked → 401, read-scoped
  → 403, write-scoped → granted with its key, attributed in the `[WRITE]` log line as every
  judged write is, never logging the secret or hash. `admit_write` calls it after its
  open-mode shortcut, exactly as today (D3). Verify: the existing write-admission and
  attribution suites under `core/registry/tests/` pass unchanged (library integration).
  Done: `presented_key` reads the bearer (another scheme sends none) and `judge_key` judges
  it and records the judgement; `admit_write` calls both after its open-mode shortcut, and
  `refuse_missing_key` records a check with no key as `no_grant`. Evidence:
  `tests/integration/test_write_admission.py` passes unchanged on SQLite and PostgreSQL —
  application integration, not library integration as planned: it drives the registry's
  served application through the typed client.
- [x] 1.2 Add the route `POST /api/v1/write-access/check` (a new module beside
  `core/registry/src/core_registry/api/validate_routes.py`, registered in
  `core_registry.main`): admitted as a signed request, it calls 1.1's helper
  unconditionally, refuses a missing bearer 401, and answers
  `{"granted": true, "scope": "write", "key_id": …, "write_key_required": …}`, writing no
  row. Verify with new library integration cases on SQLite and PostgreSQL (the latter
  through `make test-registry-postgres`), in both write-key modes, for a write-scoped,
  unknown, read-scoped and revoked key and a missing bearer, each asserting the answer, the
  attribution line and that no row changed; and a case showing an ordinary open-mode write
  with a revoked bearer still admitted as before.
  Done: `core_registry/api/write_access_routes.py` with its model in
  `write_access_model.py`, operation `write_access.check`, admitting the `seller` role and
  re-running an exact retry, registered in `core_registry.api.routes` (the aggregate router
  `main` includes) rather than in `main` itself; `key_id` is the key's integer id, as the
  administrator's key routes and the `[WRITE]` line name it. Outside the plan, moved from
  5.2: the typed call itself, `check_write_access` on both `RegistryClient` and
  `SyncRegistryClient` with `WriteAccessCheckResponse` and its `request_route` binding in
  `core/registry-client`, since the route's integration cases must drive it through the
  typed client; 5.2 keeps the classification of its 401 and 403 against an unknown route.
  Also outside the plan: `test_every_rerun_mutation_has_a_double_dispatch_case` holds every
  re-run POST to a double-dispatch case, so the check has one — an exact retry, under the
  first attempt's request id and origin, after its key is revoked writes nothing and is
  answered 401 as a check is answered now, its `[WRITE]` line `exact_retry` true — and
  `check_write_access` takes `request_id` and `origin` for it, as the client's other
  retryable calls do; the client parity and route-binding tests gained the method. The new
  public API bumps `arkhai-core-registry` to 0.11.0 and `arkhai-core-registry-client` to
  0.17.0, the registry's test dependency on the client to `>=0.17.0`, and the two exact pins
  on the client (`core/buyer`, `domains/bare_metal/buyer`) with each buyer's patch version,
  0.11.2. `docs/operator-handbook.md`'s write-admission passage said an open registry judges
  no key and that every line on one names none; both now say a write-access check judges
  and names its key. Design D3's example `key_id` is a string; the route answers the key's
  integer id, which promotion follows. Evidence:
  `tests/integration/test_write_access_check.py`, application integration (the served
  registry through the typed client), 13 passed on SQLite and its PostgreSQL variants under
  `POSTGRES_REQUIRED=1 make test-registry-postgres` (386 passed);
  `tests/integration/test_publisher_rotation.py` and `test_write_admission.py` pass;
  `make test-registry` 422 unit and 410 integration passed; `make test-registry-client`
  174 passed. `change-workflow run test-before` against 67b9a6da: the twelve check cases
  fail there, the route not served, and only the ordinary open-mode write passes.
- [x] 1.3 Verify the section: 1.1–1.2's suites pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none exercises the check; `multi_registry` exercises the registry's
  unchanged write admission. The `registry` smoke marker is in no lane. The check is tested
  by `core/registry`'s `test_write_access_check.py`, and unchanged admission also by its
  `test_write_admission.py`. None is owed: the CLI's use of the check is proven at
  application integration in section 8 (D15).
  Done: `change-workflow run pre-commit connect-compute-storefront-cli --base origin/dev`
  (the change lands on `dev`): the relock, the packaging check and the workflow's default
  checks passed, and two failures were this session's environment rather than the change.
  `make test` stopped at `test-deployment-packaging`, whose `make -C helm test-render` found
  no `helm` binary, after every suite before it passed (`scripts/tests` 1540 passed); the
  targets after it, run alone with `make -k`, all passed. `make check-repository` failed
  only `check-citations`, whose `CHANGE_WORKFLOW_PYTHON` reads the installed
  `change-workflow` launcher's `/bin/sh` shebang; the same script run with the workflow's
  own Python reports every citation resolving.

  Fixed after the implementation review of `5627779ec`:
  - 48 O12: D3 and both deltas state that the check changes no registry state beyond the
    replay entry of its signed request, and the granted-check case asserts exactly one
    entry is added. No registry code changed. Evidence: `core/registry` `make test`
    (integration among them), 412 passed, 388 skipped. The round's whole-repository checks
    are recorded under section 6.

  Fixed after the implementation review of `e3af302d2`:
  - 73 O5: D3's example states `key_id` as an integer, and the registry client refuses a
    `granted` or `write_key_required` that is not a boolean
    (`WriteAccessCheckResponse.from_dict`). The route's contract is unchanged. Evidence:
    `core/registry-client` unit `test_write_access.py`, both booleans and malformed
    strings, in the project's 193 passed; 6 of its cases fail against `e3af302d2`. The
    round's whole-repository checks are recorded under section 6.

## 2. The installed marker and the storefront's status

Delivers the public `[StorefrontConnection]` section with its `installed` marker, read and
validated by both storefronts, and the connection id the storefront loaded in its signed
system status (D2, D7, D14; `seller-connection`, "The acknowledgement is installed in the
window and verified once the storefront runs on the keys"; `settlement-configuration`'s
"A malformed marker" scenario). Touches `core/storefront`, `core/storefront-client`, and
both storefronts' status.

- [x] 2.1 Add the section's typed model, `core/storefront/src/core_storefront/connection_config.py`:
  `service_document`, `environment`, `directory_principals`,
  `payout_probe_interval_seconds` (default 30), `payout_probe_timeout_seconds` (default 10)
  and `payout_clock_margin_seconds` (default 60), with no default for the first three
  (D7); and `installed` holding `connection`, `case` (`paid` or `introductions`) and `owns`,
  a list of `{setting, sha256}` (D1). A marker with no connection id or an unknown case is
  refused naming the setting, never a value. Verify with unit tests of every field, each
  default, and each refusal.
  Done: `StorefrontConnectionConfig`, `InstalledConnection` and `OwnedSetting`, read by
  `storefront_connection_config`, which lowercases keys at every depth and raises
  `StorefrontConnectionConfigError` outside the `ValidationError` handler, naming
  `StorefrontConnection.<path>`. A key the section does not read is ignored, as the
  bare-metal settings' `_Section` ignores one, so a storefront still starts on a marker a
  newer CLI wrote; the models' JSON Schema is closed, so each chart's values schema refuses
  one where values are written. A section that is not a table is refused. Evidence:
  `core/storefront/tests/unit/test_connection_config.py`, unit, 21 passed: each field in
  any case, each default, and a refusal for every constraint, each naming its setting.
- [x] 2.2 Make both storefronts refuse to start on a malformed marker, naming the setting:
  the VM storefront's settings validation (`domains/vms/storefront/src/market_storefront/utils/config.py`)
  and the bare-metal storefront's (`arkhai_bare_metal_storefront/config.py`). A storefront
  with no `[StorefrontConnection]` section starts as before. Verify with each storefront's
  startup-validation tests (unit).
  Done: the VM storefront's `storefront_connection()` reads the section from its settings,
  and `server._build_vm_services` calls it among the checks before anything is built,
  beside `negotiation_multiplier_floor()`. The bare-metal settings gain
  `storefrontconnection`, so `load_storefront_settings` refuses a malformed marker as
  `BareMetalConfigurationError`, naming `storefrontconnection.installed.case` in that
  storefront's lowercase form. Outside the plan: both chart values schemas now type the
  section (bare metal's generated from its settings, the VM's from a new
  `values_schema.py` entry), regenerated with `make helm-values-schema`, with a schema case
  in each storefront's `test_values_schema.py`; the storefront, bare-metal and umbrella
  charts take 0.7.0, 0.7.0 and 0.10.0. Evidence: the VM storefront's
  `tests/unit/test_storefront_connection_setting.py`, unit over a Dynaconf source, 2
  passed (no section, and a marker read in any case; the refusal itself is the shared
  model's); bare metal's `tests/test_config_loader.py`, unit over the configuration files
  the loader reads, overlay included, 3 new cases passed. The VM storefront's startup
  refusal is also shown through its real lifespan in
  `tests/integration/test_storefront_connection_status.py`: an unknown case refuses
  startup naming the setting and not the value, with no container, database or loop.
- [x] 2.3 Report the loaded connection id, or none, in the signed system status: the VM
  storefront's `models/system_status_models.py` and `services/system_service.py`, the
  bare-metal storefront's status in `arkhai_bare_metal_storefront/api.py`, the shared model
  `core_storefront/models/system_models.py`, and the client's
  `storefront_client/models.py` and `fixtures/system_status.py`; `status` prints it
  through `core_storefront/administrator_output.py`. Verify with application integration
  cases in both storefronts, through the typed storefront client signed as an
  administrator, for a configuration with an installed marker and one without; and that
  the storefront's principal alone, admitted as `seller`, is still refused the status.
  Done: `storefront_connection` on the shared `SystemStatusResponse`, which the VM model
  inherits, and on `BareMetalSystemStatusResponse`, which does not; neither model is on the
  unauthenticated health routes. Each composition reads the marker once at startup and its
  status reports what it read: the VM's `SystemService` takes it from
  `_build_vm_services`, and bare metal's runtime from `build_runtime_from_configuration`,
  reported in `runtime.status()`, not `api.py`, which only validates the report. The
  client's `HealthResponse.storefront_connection`, and in `fixtures/system_status.py`
  `build_storefront_connection_status` for consumers' tests and
  `validate_storefront_connection` for producers'; `status_document` prints `None` for a
  status that omits it. Evidence: application integration,
  `tests/integration/test_storefront_connection_status.py` in each storefront (VM 4
  passed, bare metal 3 passed): the real app and lifespan from configuration (bare metal's
  marker in its secret overlay), status read through `StorefrontClient` signed as an
  administrator with a marker and without, and the storefront's own principal, which no
  administrator lists, refused 403. Unit: `core/storefront-client`'s
  `tests/test_health_response.py`, 33 passed, and core's
  `tests/unit/test_administrator_output.py`, 4 passed. Full suites: `core/storefront` 324,
  `core/storefront-client` 151, bare metal 814 and the VM storefront 776 passed.
  `change-workflow run test-before` at 8f989854: bare metal's three loader cases fail
  there, two with an `AttributeError` on the settings' missing `storefrontconnection`
  and the refusal with `DID NOT RAISE`; core's two output cases fail, one as an assertion
  and one with a `KeyError` on the missing key; bare metal's two status cases fail as
  assertions, the status omitting the field, and its 403 case passes there, as before. Versions: `arkhai-core-storefront` 0.23.0,
  `arkhai-core-storefront-client` 0.33.0, `arkhai-vms-storefront` 0.34.0 and
  `arkhai-bare-metal-storefront` 0.35.0, both storefronts' floors raised to them; the
  exact pins moved with patch bumps: `arkhai-kit-capacity-publication` 0.14.2,
  `arkhai-compute-provisioning-service` 0.31.1 and `arkhai-apicredits-storefront` 0.25.1.
- [x] 2.4 Verify the section: 2.1–2.3's suites pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none; the `storefront` smoke marker is in no lane. Both storefronts'
  `test_storefront_connection_status.py` (application integration) read the status with a
  marker and with no connection; none exercises a marker end to end, and none is owed
  (D15).
  Done: `change-workflow run pre-commit connect-compute-storefront-cli --base origin/dev`:
  the relock, the packaging check and the workflow's default checks passed, and the two
  failures were the same environmental ones as 1.3's. `make test` stopped at
  `test-deployment-packaging` for want of a `helm` binary, every suite before it passing,
  and the targets after it, run alone with `make -k`, all passed; `check-citations` ran
  under `/bin/sh`, and run with the workflow's Python reports every citation resolving.
  The charts' render tests, which read the regenerated values schemas through `helm
  template`, are the suite this session could not run; the values-schema cases in each
  storefront's suite pass, and the committed schemas match the generator.

  Fixed after the implementation review of `5627779ec`:
  - 48 O1: both storefronts report the connection only while every setting the marker owns
    resolves to the installed value (`core_storefront/connection/reporting.py`), and
    otherwise report none and log the differing settings by name. A setting stated in
    another form, or two `[[DisputeCredential]]` entries for one authority, differ. The
    existing startup refusals are unchanged. Evidence: `core_storefront` unit
    `test_connection_reporting.py`, and application integration
    `test_storefront_connection_status.py` in both storefronts (VM storefront 1176 unit
    passed, 1 skipped, and 792 integration passed, 3 skipped; bare metal 837 passed). Run
    against `5627779ec`, the unit file does not import and each storefront's new override
    case fails. The round's whole-repository checks are recorded under section 6.

## 3. `market_config`'s backup path, guarded removal and explicit layers

Delivers the configuration library's parts of the install machinery: the atomic
replacement's caller-chosen backup path and its mode with no backup, the guarded removal,
and the explicit-layers resolution both storefronts' settings sources accept (D1, D11, D12,
D14). Touches `kit/config` and both storefronts' settings sources.

- [x] 3.1 Give `atomic_write_with_backup`
  (`kit/config/src/market_config/settlement_migration.py`) a caller-chosen backup path and
  a mode that writes no backup, keeping its stale-original checks; the migration's calls
  keep `<file>.bak` as their default. Verify with unit tests: a per-connection backup
  written exclusively at 0600, no backup in the no-backup mode, a changed original refused
  in both, and the migration's existing tests unchanged.
  Done: `backup_path` defaults to `BACKUP_BESIDE_FILE` (`<file>.bak`), takes a path, or
  `None` for no backup, and the function returns the backup's path or `None`; the private
  `_atomic_write_with_backup` it wrapped is gone, the migration calling the public one. A
  changed original is now `StaleConfigurationError`, a `SettlementMigrationError`, so the
  CLIs that catch the latter around both migrations are unchanged and a caller can tell a
  stale file apart. The backup's directory is the one fsynced after it is created, which
  matters once it may differ from the file's. Evidence: `kit/config`'s
  `tests/unit/test_guarded_file_operations.py`, unit on real files: a chosen backup at
  0600 from a 0640 file, an existing backup at the chosen path refusing with nothing
  changed, no backup in the mode with none, the default beside the file, and an original
  changed before the call refused in both modes — the first staleness check; the second,
  after the backup is created, and that backup's removal on refusal are not exercised;
  `make test` in `kit/config`, 291 passed, the migration's tests among them unchanged.
  `change-workflow run test-before` at 67b9a6da, the round's base: the file fails at
  collection there, importing names only this section adds.
- [x] 3.2 Add the guarded removal beside it: rename to a private name in the same
  directory, compare with the written digest, delete only on a match, otherwise link back
  to the overlay's path without replacing a file there, keeping the private copy when the
  path is taken, and report the conflict (D1). Verify with unit tests: an unchanged file
  removed; an edit landing before the rename refused with the file back in place; a new
  file at the path after the rename left untouched with the private copy kept.
  Done: `guarded_remove(path, written_sha256=…, rename=os.rename)` returns
  `GuardedRemoval(removed, kept_at)`; the private name is the file's own name inside a
  fresh `mkdtemp` directory beside it, so the rename replaces nothing, and a symlink or a
  file that cannot be read is never deleted: it is linked back, the read's error raised.
  `kept_at` is the path when the file is back there, or the private copy when a new file
  took the path; the caller reports the conflict from it. A missing file raises
  `FileNotFoundError`. `rename` is the injected move to the private name, the seam a test
  lands an edit through in the window after it. Evidence: the same unit file, the three
  cases planned (the new file after the rename made through an injected `rename`), a
  symlink linked back unfollowed, an unreadable file put back with its `PermissionError`,
  and a missing file.
- [x] 3.3 Add the explicit-layers resolution to `market_config` (`config_loader.py` or a
  new module beside it): the storefront's layer files named as paths, the secret overlay
  as one of them or held in memory, and the environment, with the layers' precedence and a
  higher list replacing a lower one whole (`market_config.resolution`). Make the VM
  storefront's settings (`market_storefront/utils/config.py`) and the bare-metal
  storefront's `settings_source` accept it beside their fixed XDG files. Verify with unit
  tests: for each storefront, resolving named files and an in-memory overlay gives the
  same settings as its own loader reads from the fixed files holding the same bytes.
  Done: `market_config/explicit_layers.py`: `StorefrontLayers(public, overlay)`, the
  overlay a path, its TOML bytes held in memory, or none, and `storefront_settings`, the
  one Dynaconf construction both storefronts' `settings_source` now call, taking
  `layers=None` for the fixed XDG files present, as before. The VM storefront's seam is
  `market_storefront.settings_source.settings_source(layers)`, which
  `utils/config.py`'s accessors already take as `source`; bare metal's is its
  `config.settings_source(layers)`, which `load_storefront_settings(source)` takes. A
  named file that is not a readable file is refused, `StorefrontLayerError`, naming its
  path. An in-memory overlay goes through Dynaconf's own TOML loader as text, then the
  environment is loaded again, as Dynaconf does after its includes, so it stays last
  over a key the overlay also sets.
  Differs from the plan: the storefronts' loaders do not replace a lower layer's list
  whole — Dynaconf with `merge_enabled` concatenates a list stated in two layers, the
  packaged defaults included — and this resolution merges as they do, since the verify
  clause, D12 and the `seller-connection` delta all ask for what the storefront's own
  loader reads; `market_config.resolution`'s replacement is not what either storefront
  reads. The loaders' concatenation, against `settlement-configuration`'s "Uniform
  configuration precedence and secret placement", is recorded as unowned work in
  `openspec/changes/README.md`, "Unowned work with no campaign", under its own found-by
  line. For 4.3, a list the
  overlay would drop from a lower layer therefore cannot arise under today's loaders; see
  the section's handoff. Evidence: unit, over real files and Dynaconf: `kit/config`'s
  `tests/unit/test_explicit_layers.py`, 6 passed, the shared construction's own cases — an
  in-memory overlay winning over the public layers and writing no file, lists
  concatenating with the packaged defaults', the environment winning over a key the
  overlay sets in either form, the fixed files read with no layers, and a missing and an
  unreadable named layer refused naming its path; and each storefront's parity with its
  own loader, bare metal's `tests/unit/test_explicit_layers.py`, 3 passed (the overlay in
  memory and as a file each giving the fixed files' `as_dict()`, a `[[DisputeCredential]]`
  in two layers and an environment value among them, and the validated
  `BareMetalStorefrontSettings` equal, marker and `[registry.auth]` read), and the VM's
  `tests/unit/test_explicit_layers.py`, 2 passed (both overlay forms giving the fixed
  files' `as_dict()` and `storefront_connection()`). The storefront test files import
  only what this section adds, so `test-before` would fail them at collection.
  Versions: `arkhai-kit-config` 0.7.0, both storefronts' floor on it raised to `>=0.7.0`, their own
  versions already bumped in section 2; `make lock` relocked the projects.
- [x] 3.4 Verify the section: 3.1–3.3's suites pass, `make check-architecture` passes,
  and `change-workflow run pre-commit connect-compute-storefront-cli` reports no failure.
  End-to-end: none; the storefronts' loading from their fixed files is exercised by every
  lane, unchanged.
  Done: `make test` in `kit/config` (291), `domains/bare_metal/storefront` (818) and
  `domains/vms/storefront` (1177 unit, 776 integration) passed, the publication
  migration's tests, which call the atomic write, among them; `make check-architecture`
  passed. `change-workflow run pre-commit
  connect-compute-storefront-cli --base origin/dev`: the relock, the packaging check and
  the workflow's default checks but one passed. `make test` stopped at
  `test-deployment-packaging` for want of a `helm` binary, every suite before it passing
  (`scripts/tests` 1540 passed), and the targets after it, run alone with `make -k`, all
  passed; `check-citations` ran under `/bin/sh`, and run with the workflow's Python reports
  every citation resolving, as in 1.3 and 2.4. New to this session's sandbox, `scripts/openspec
  validate --strict` could not start: `bunx` found its package cache read-only (EROFS), so
  the strict validation is owed to the next run that can open it; this section changes no
  spec delta.
  Handoff for section 4: the install calls `atomic_write_with_backup(…,
  backup_path=<overlay>.<connection>.bak)` and the restore `backup_path=None`, catching
  `StaleConfigurationError` for a file changed meanwhile; a rollback of a created overlay
  calls `guarded_remove` and reports from `kept_at`. D12's judgement resolves the
  candidate through each storefront's `settings_source(StorefrontLayers(public=(config,),
  overlay=candidate_bytes))`, which `core/storefront` cannot import: the compositions
  supply it, as they supply the checks. A list the overlay would drop from a lower layer
  cannot arise while the loaders concatenate, so 4.3's refusal is best written as a
  comparison of each lower layer's list entries with the resolved candidate's, which holds
  whatever the loaders do, and its unit test drives it through a resolution that drops
  one.

  Fixed after the implementation review of `5627779ec`:
  - 50 F7: an overlay held in memory is loaded under the fixed source `secret overlay (in
    memory)` and leaves no value in the settings' history, with the TOML loader's merge (a
    parity case against the same overlay in a file). It stays in memory; nothing is staged
    on disk.
  - 48 O4: the operation's backup is staged and linked into place, so it is whole or
    absent; `recover_guarded_removal` finishes a removal stopped after its rename, in its
    private holding directory only, deleting the written bytes, linking an edit back
    without replacing, and touching nothing it cannot judge. The settlement migration's
    behaviour is unchanged.
  Evidence: `kit/config` unit tests, 299 passed. Run against `5627779ec`, the two changed
  test files do not import. The round's whole-repository checks are recorded under section
  6.

  Fixed after the implementation review of `e3af302d2`:
  - 73 O3: an overlay held in memory is merged before the environment layer is applied
    once, so the environment merges over it as over the same overlay in a file, lists
    included. It stays in memory, with nothing staged on disk. The duplication the shared
    loaders carry stays unowned and untouched. Evidence: `kit/config` unit
    `test_explicit_layers.py`, an environment-merge parity case over plain, merge and
    unique lists, in the project's 307 passed; 4 cases fail against `e3af302d2`. The
    round's whole-repository checks are recorded under section 6.

## 4. The install machinery and its custody

Delivers, in `core/storefront`, the provider-neutral lifecycle of an installation: the
explicit inputs and their refusals before the start, the overlay merge with the ownership
mark, the per-operation backup, the guarded rollback, the write-ahead state record with its
phases and lapse rules, the client key and device code custody, and the judgement of manual
values over the resolved configuration (D1, D8, D12; `seller-connection`, "Issued
credentials are installed into the existing secret overlay only", "A manually owned value
is never overwritten silently", "An interrupted connection resumes from its state record").
Touches `core/storefront` only: new modules under `core/storefront/src/core_storefront/connection/`.

- [x] 4.1 Explicit inputs and refusals before the start (D1): `--config`,
  `--secrets-file` and the credential (`[Identity] credential_file` or
  `--credential-file`); refuse, naming each, an unreadable configuration, an overlay or a
  directory beside it the CLI cannot write, and any path-valued setting the run reads, such
  as a `ca_bundle_path`, that names no readable file where the CLI runs. Verify with unit
  tests of each refusal, each changing nothing.
  Done: `core_storefront/connection/inputs.py`, `check_connection_inputs(config=,
  secrets_file=, credential=, path_settings=, resuming=None)`, the credential and the
  `(setting, path)` pairs taken as resolved input from the caller, raising
  `ConnectionInputError` with every problem at once (`problems`). A configuration that is
  not a readable file or does not parse — JSON for a `.json` file, TOML otherwise — is
  refused without the parser's text; the overlay must be a regular file (by `lstat`, so a
  symlink is refused, as the installation refuses it) that is readable and writable
  where it exists, and its directory writable and searchable, a missing overlay accepted;
  a missing directory is refused. Outside the plan, it also refuses another operation not yet ended,
  as the install does at write time: an operation backup beside the overlay, or a state
  record, unless `resuming` is that operation's record, whose own record and the backup it
  names refuse nothing. It returns `ConnectionInputs` with the public configuration's own
  settings, which 4.3 uses to tell a public value from a lower layer's. The flags
  themselves are section 8's. Evidence:
  `core/storefront/tests/unit/test_connection_inputs.py`, unit on real files, 16 passed:
  TOML and rendered JSON accepted, a missing overlay accepted, and each refusal — an
  unreadable, a missing and an unparseable configuration (its text not repeated), a
  read-only overlay, a symlinked overlay, an unwritable and a missing overlay directory, an unreadable
  credential, a path setting naming a missing path, another operation's backup and
  another operation's state record — each asserting the tree's names, modes and bytes
  unchanged; four problems named at once; and a resumption accepted beside its own record
  and backup, then refused for another operation's backup. The five cases that rely on a
  file's mode refusing access are skipped when run as root.
- [x] 4.2 The overlay merge (D1): with `tomlkit`, write only the connection's values —
  `[registry.auth]` entries, `[Settlement.arkhai_payments].api_key`, the matching
  `[[DisputeCredential]]`'s `api_key`, and `[StorefrontConnection.installed]` with its
  `owns` digests — keeping every other value and comment; create a missing overlay
  exclusively at 0600 with no backup; otherwise write `<overlay>.<connection>.bak` through
  3.1; refuse a new operation while another connection's backup exists, naming it. Verify
  with unit tests: first installation, an existing overlay with a wallet key and comments
  kept byte-for-byte, another operation's backup refusing, and no secret in any output.
  Done: the typed input is `ConnectionValues(connection, case, registry_keys,
  payments_key, dispute, dispute_key)` in `connection/settings.py`, its secrets out of its
  `repr`, with `DisputeBinding` and one class per installed setting
  (`RegistryKeySetting`, `PaymentsKeySetting`, `DisputeKeySetting`), each giving its
  ownership path, the forms another layer may state it in, and where it is written;
  `owns()` is the mark, the SHA-256 hex of each value. `connection/overlay.py`:
  `merge_connection_values` (tomlkit), `read_overlay` (its `OverlaySnapshot` keeping the
  bytes out of its `repr`), `intended_write`, `write_overlay` (a missing overlay created
  whole, with no backup: staged at 0600 in a private file beside it, then linked into
  place, which refuses a path already taken, so a stop never leaves a partial overlay;
  otherwise
  `atomic_write_with_backup(…, backup_path=<overlay>.<connection>.bak)`), `backup_path`,
  `operation_backups`, `open_operation_backups`, `refuse_open_operations(overlay,
  own_backup=)`, `overlay_sha256` and `content_sha256`. `connection/installation.py`
  splits the install so its write is recorded ahead (4.5): `prepare_installation` reads,
  judges (4.3) and states the write — `OverlayWrite(written_sha256, created, backup)`,
  `.recorded()` its record form — and `install_prepared` makes it. A section is found in
  any case and written into under the seller's spelling rather than doubled; a replaced
  value keeps its trailing comment; a `[[DisputeCredential]]` for the same authority has
  its `api_key` set in place, else one is appended. Another operation's backup refuses;
  the operation's own, `<overlay>.<connection>.bak`, refuses nothing when it is an exact
  copy of the overlay, a write that never landed, which is discarded before writing
  again, and is refused, named, when it differs; the migration's `<overlay>.bak` is no
  operation's. A parse failure of the overlay is refused without the parser's text.
  Evidence: `core/storefront/tests/unit/test_connection_overlay.py`, unit on real files
  and the explicit-layers resolution, 10 passed: a first paid installation (0600, no
  backup, the three values, the marker valid under `storefront_connection_config` with
  each digest); an existing 0640 overlay with a wallet key and comments kept as a byte
  prefix, its backup at `<overlay>.<connection>.bak` holding the original at 0600; a
  section spelled `[REGISTRY.auth]` written into with its comment; a replaced registry key
  keeping its trailing comment, asserted byte for byte; a listed dispute credential
  replaced in its entry; another operation's backup refusing, naming it, nothing changed;
  an own backup that differs refusing, naming it; a migration's `.bak` not refusing; an
  overlay edited between read and write refused `StaleConfigurationError` with nothing
  written; and a sentinel secret absent from the values' `repr`, the write's `repr`, the
  overlay snapshot's `repr`, a manual-value refusal and a malformed overlay's refusal;
  nothing under `connection/` logs.
- [x] 4.3 The ownership mark and the judgement of manual values (D12): build the candidate
  overlay in memory, resolve it through 3.3 with the public file and the environment, and
  refuse, naming the setting, its layer and its form, never its value: a failed validation
  (an `api_key` beside a public `api_key_env`); a credential already stated in another
  layer or form (a public `[[DisputeCredential]]` for the same authority); a list the
  overlay would drop from a lower layer; and an overlay value with no matching `owns` entry
  unless `--replace-manual`, whose old value goes to the backup. Verify with unit tests of
  each refusal and of a listed value whose digest matches, one the seller changed, and one
  not listed.
  Done: `connection/judgement.py`, `judge_candidate(current, values, overlay_path=,
  public=, resolve=, replace_manual=False) -> bytes`, over the port
  `ConfigurationResolver`, a Protocol `(overlay: bytes | None, *, validate: bool) ->
  Mapping[str, Any]` the composition supplies; with `validate` it raises
  `ConfigurationRefused` (its message names settings, never values) when the storefront's
  validation fails. The layers below the overlay are resolved without validation, since
  they need not be valid alone (a wallet key may live only in the overlay); only the
  candidate is validated. The overlay's own other form of a credential the connection
  would install — `[Settlement.arkhai_payments].api_key_env`, or `api_key_env` on a
  same-authority `[[DisputeCredential]]` — is refused naming the setting, `secret
  overlay` and the form, whatever `replace_manual` says. `ManualValueRefusal` gathers every `ManualValueProblem(setting,
  layer, form, reason)` before it is raised. Lookups are case-insensitive on section and
  key names; a registry URL is matched exactly. The layers named: `secret overlay`,
  `public configuration` where the public file states it, `packaged defaults or
  environment` where only the resolution below the overlay does (the resolution does not
  tell those two apart), and `resolved configuration` for a validation failure, whose
  setting is the storefront's message. The list refusal compares every list the
  resolution below the overlay gives with the candidate's resolution and refuses one
  missing an entry, naming it and its layer. Evidence:
  `core/storefront/tests/unit/test_connection_judgement.py`, unit, 17 passed, over
  `market_config.explicit_layers.storefront_settings` with a packaged-defaults file and a
  validator double refusing both Payments forms: a listed value with a matching digest
  replaced; one the seller changed and one not listed each refused naming
  `registry.auth."<url>"`, `secret overlay`, `key`; `replace_manual` installing with the
  old value in the backup; a public `api_key_env` refused as `public configuration`,
  `api_key_env`, beside the validator's refusal; the same form in the environment refused
  as `packaged defaults or environment`; a public `[[DisputeCredential]]` for the same
  authority in either form refused with both files unchanged; the overlay's own
  `api_key_env` for Payments and for the same authority's dispute credential each refused
  as `secret overlay`, `api_key_env`, with and without `replace_manual`; one for another authority
  accepted; a public registry key refused; a validator's refusal carried by name; lower
  layers that fail a validator alone (no wallet below the overlay) accepted; a list
  dropped under a list-replacing resolver double refused naming `DisputeCredential` and
  the same inputs accepted under the real concatenating resolution; and two problems named
  at once, the sentinel absent.
- [x] 4.4 The guarded rollback (D1): compare the overlay with the digest the state record
  keeps; on a match restore the backup through 3.1's no-backup mode, or remove a created
  file through 3.2; on a difference roll nothing back, keep the backup, report the conflict
  naming the overlay, the backup and the connection's values, exit non-zero and leave the
  phase. Verify with unit tests: an unchanged overlay restored with no other backup, a
  created file removed, an edited overlay refused with its backup kept.
  Done: `connection/rollback.py`, `roll_back_overlay(overlay, written_sha256=, created=,
  backup=, settings=) -> RolledBack(overlay, outcome)`: an overlay still holding exactly
  its backup's bytes was never replaced — stopped after the backup, before the write — so
  the backup is discarded and nothing else changes (`not_written`); on a match, a restore through
  `atomic_write_with_backup(…, backup_path=None)` then the backup's removal, or
  `guarded_remove` for a created file (`restored`, `removed`); otherwise `RollbackConflict(overlay, backup,
  settings, kept_at)`, its message naming the overlay, the backup and the settings by
  path. A `StaleConfigurationError` during the restore, a guarded removal that keeps the
  file, a missing overlay, a missing backup and no backup named for an overlay the
  operation did not create are each a conflict. It touches no state record, so the phase
  stays. Evidence: `core/storefront/tests/unit/test_connection_rollback.py`, unit on real
  files, 7 passed: an overlay that was 0640 before installation restored to its original
  bytes, at the 0600 the installation wrote it, with only the overlay left; a created
  overlay removed; an edited overlay refused, as the seller left it, its backup kept, the
  conflict naming both files and the setting and not the sentinel; an edited created
  overlay kept; a removed overlay a conflict with its backup kept; a removed backup a
  conflict naming it missing, the overlay unchanged; an overlay never replaced, its
  backup discarded and the overlay alone left. Not exercised: a change between the
  comparison and the restore, which the atomic replacement offers no seam for, and an edit
  during the guarded removal, which `kit/config`'s suite exercises.
- [x] 4.5 The write-ahead state record and custody (D8): an owner-only JSON record beside
  the overlay with the connection id, service origin, environment, case, registries,
  `replaces`, phase (`starting`, `started`, `redeeming`, `installed`, `acknowledging`,
  `acknowledged`, `verifying`, `verified`, `disconnecting`), the request in flight (its
  request id and canonical body, written atomically before it is sent), the written digest
  and whether the file was created; the client key generated exclusively as an owner-only
  `secret_file.v1` credential and the device code in its own owner-only file, both deleted
  at `verified` or the connection's end. The resume rules are a pure function of the record
  and the provider's answer: `starting` resumes as a new connection; `started` keeps
  polling and ends only on the provider's answer; past the window, `redeeming` or
  `installed` with no acknowledgement sent lapses and rolls back; an acknowledgement in
  flight is re-sent as its exact retry; `acknowledged` and `verifying` never lapse;
  `disconnecting` re-sends its disconnect; the case is kept. Verify with unit tests of the
  record's atomic writes and modes and of every resume rule, with an injected clock.
  Done: `connection/state.py`, `ConnectionState` (closed pydantic: `connection`,
  `service_origin`, `environment`, `case`, `registries`, `replaces`, `phase`, `request`,
  `issued_at`, `overlay`) with `RequestInFlight(operation, request_id, body, written_at)`
  and `OverlayWritten(written_sha256, created, backup)`; transitions `sending(…, now=,
  phase=)`, `installing(intended)`, which records the overlay write ahead of it keeping
  the phase and request, `advanced(phase, …)` and `with_installation(written)`; a phase a
  request opens (`redeeming`, `acknowledging`, `disconnecting`) refused without it, as is
  a write recorded in `started` without the request whose answer issued it, and
  `installed` without its issue instant and write. The record is
  `<overlay>.connection.json`: `create_state_record` links a staged 0600 file into place,
  refusing while a record exists; `write_state_record` renames one over it; each fsyncs
  file and directory. `connection/custody.py`: `create_client_key` generates an Ed25519
  `secret_file.v1` key exclusively at `<overlay>.connection-client-key` through the
  identity kit's providers, returning its principal; `keep_device_code` stores the code
  exclusively, owner-only, at `<overlay>.connection-device-code`; `discard_custody`
  deletes both. `connection/resume.py`: `resume_step(state, now=, answer=None,
  overlay_sha256=None, backup_present=False)`, pure, with `ProviderAnswer(kind)` and the
  steps `StartNew`, `Poll`, `Resend`, `SendAcknowledgement`, `Install`, `Installed`,
  `ContinueVerification`, `Advance`, `Lapse(case, roll_back)`, `Ended(case, reason)`,
  `Unchanged` and `Done`; `REDEMPTION_WINDOW` is ten minutes. Differs from the plan: the
  window is judged from the instant the issuing request was written ahead, which precedes
  the issue on any clock, so the CLI's window never outlasts the provider's: `issued_at`
  is that instant, and a redeem whose reply was lost, whose issue is unknown, is judged
  from its own `written_at`; an instant at or after the anchor plus the window is past it.
  The overlay write is recorded ahead in `started` or `redeeming`, and a record holding
  one was issued credentials whatever its phase, so it is judged by the window from its
  request in flight, `started` included: within the window, a write the overlay's digest
  shows landed is `Installed` with nothing written again, and otherwise the request is
  re-sent exactly; past it nothing more is sent and the operation lapses, rolling back a
  write that may have landed (the overlay at the digest, the own backup there, or a
  created overlay present at other bytes) — the rollback then tells a write that never
  replaced the overlay, or one edited since, apart — and rolling nothing back for one that
  certainly never landed; a re-sent request refused as lapsed lapses the same way.
  `started` with no write recorded keeps polling with no window, a poll in flight re-sent
  exactly. Differs from the plan: D8 has an acknowledgement in flight refused as lapsed
  take the lapse, while the `seller-connection` delta says an operation in `verifying`
  must not lapse and a lost `verified` acknowledgement never restores the replaced
  connection's values; the code follows the delta, so a `verified` acknowledgement
  refused as lapsed ends the operation, `Ended(case, "refused")`, with nothing rolled
  back, while an `installed` one refused as lapsed lapses and rolls back. Evidence:
  `core/storefront/tests/unit/test_connection_state.py`, unit on real files, 13 passed:
  the record's path, 0600 mode and round trip; a second operation refused with the first
  record unchanged; a replacement at 0600 leaving no staged file; no record, and a
  malformed one refused without its content; the transitions, `with_installation` taking
  the issuing request's `written_at` as `issued_at`; the phase invariants; an undefined
  field refused; the client key 0600, its principal the kept key's, a second generation
  refused with the key unchanged; the device code 0600, exclusive, and both deleted.
  `tests/unit/test_connection_resume.py`, unit on an injected instant, 37 passed, which
  judge the window's anchor and close: every phase without an answer and with each answer
  it can have — `started` polling days later and ended only by `denied` or `expired`,
  `redeeming` re-sent a second before the close and lapsed at the close and days after,
  `installed` acknowledged before the close and lapsed with a rollback at it and after, an
  `installed` acknowledgement in flight re-sent days later and advancing on `recorded`,
  lapsing with a rollback on `lapsed` and unchanged when unanswered, a `verified` one
  re-sent, advancing on `recorded`, unchanged when unanswered and ended `refused` with no
  rollback on `lapsed`, `acknowledged` and `verifying` continuing days later,
  `disconnecting` re-sent until recorded, `verified` done, the case kept in a lapse of
  either case, an answer a phase cannot have refused; and an overlay write recorded ahead
  found landed (`Installed` within, a rolled-back lapse past), not landed (re-sent within,
  nothing rolled back past), possibly landed and edited (rolled back past), a re-sent
  redeem refused as lapsed lapsing, and a write recorded while polling judged by the same
  window (`Installed` or a poll re-sent within, a lapse with and without a rollback days
  later, a lapse on `lapsed`). `tests/integration/test_connection_interrupted_install.py`,
  library integration — the preparation, the state record, the write, the resumption's
  rules and the rollback composed on real files, the candidate resolved through Dynaconf's
  explicit layers — 5 passed: an install stopped after its write, resumed within the
  window and found installed with the overlay unwritten, and past it lapsed and restored
  by `roll_back_overlay`; an install stopped after its backup and before the replacement,
  resumed within the window, re-sent and written again, its own backup refusing nothing,
  and past the window rolled back as `not_written`, its backup discarded and the overlay
  untouched; and one stopped before its write, past the window, rolling nothing back.
  `make test` in `core/storefront`, 432 passed. Versions: `arkhai-core-storefront` stays 0.23.0; its
  requirement on `arkhai-kit-config` is now `>=0.7.0` and `tomlkit` a direct dependency,
  relocked with `make lock`.
  Handoff for section 8: judging before the start needs `ConnectionValues` with
  placeholder values of the issued shapes, since the keys and the connection id are issued
  only at redeem; `prepare_installation` judges again with the real values. The record
  keeps the canonical body of the request in flight, which carries the device code if the
  provider's token request does, beside the code's own owner-only file; that is to be
  decided once the provider's wire is published. An `issued` answer in `started` installs
  with no window judged before the write is recorded, which holds only if every poll is
  the redeem; that too waits on the wire. The composition's resolver must raise
  `ConfigurationRefused` with a message naming settings and never values: Pydantic's
  `ValidationError` text carries `input_value=…`, so the adapter builds its message from
  the errors' locations and messages, as the storefronts' loaders do. A replacement rewrites `owns` with its own settings alone, so a predecessor's
  value it does not overwrite then reads as manual, which 8.4 must settle. The install's
  order is `prepare_installation`, then `write_state_record(…, state.installing(
  prepared.intended.recorded()))`, then `install_prepared`, then `with_installation`; a
  resume reads `overlay_sha256(overlay)` and whether the recorded backup exists for
  `resume_step`, and passes its record to `check_connection_inputs(resuming=)`.
- [x] 4.6 Verify the section: 4.1–4.5's suites pass, `make check-architecture` passes,
  and `change-workflow run pre-commit connect-compute-storefront-cli` reports no failure.
  End-to-end: none; the lifecycle runs only through the CLI, proven at application
  integration in section 8 (D15).
  Done: `make test` in `core/storefront`, 432 passed; `make check-architecture` passed;
  `change-workflow run pre-commit connect-compute-storefront-cli --base origin/dev`: the
  relock, the packaging check, the whole of `make test` and the workflow's default checks
  passed, strict validation among them; `check-citations` failed only for running under
  `/bin/sh`, as in 1.3, and run with the workflow's Python reports every citation
  resolving. The section's tests import only modules it adds, so `test-before` would fail
  them at collection. Two fresh-context checks ran over the section; what they found is
  fixed in the notes above, but for two points left to section 8 in the handoff: an
  `issued` answer in `started` before any write is recorded, and a replacement's `owns`.

  Fixed after the implementation review of `5627779ec`:
  - 48 O2: registry URLs are matched with `normalize_registry_url`, later entry winning,
    in the judgement, the install and the ownership mark. A manual key under another
    spelling is refused naming it and, with `--replace-manual`, replaced under it; two
    spellings in one layer are refused naming both.
  - 50 F4 and 48 O3: an absent created overlay is removed; `OverlayWritten` records the
    replaced file's digest, so an overlay holding its original bytes with no backup is
    restored; a lapse rolls back any creating write, since an absent created overlay may
    be held aside; the conflict names the state that resolves it. Seller edits are kept,
    and there is no force option.
  - 48 O8: the inputs check refuses an overlay directory another user owns or group or
    others can write, held to the identity kit's rule by a case comparing it with the
    client key's creation (sharing the kit's function would have moved every exact pin on
    `arkhai-kit-identity`), and a configuration and overlay that are one file.
  - 48 O11: D's context and D12 state that both storefronts' loaders concatenate lists. No
    code changed, and the discrepancy with `settlement-configuration` stays unowned.
  Evidence: `core/storefront` unit and integration tests, 541 passed (the rollback file,
  15 passed, rerun after its last docstring edit). Run against `5627779ec`, the new cases
  fail: rollback 14, resume 1, judgement 9, inputs 6, interrupted install 2. The round's
  whole-repository checks are recorded under section 6.

  Fixed after the implementation review of `e3af302d2`:
  - 73 O1 and 77 F1: a backup is restored from or removed only when its digest is the
    record's `original_sha256`, which `roll_back_overlay` requires. A backup holding
    anything else is left where it is, unrenamed, and reported as a conflict asking the
    seller to move it out of the overlay's directory; once it is moved, an overlay holding
    the original bytes counts as restored. It is judged before any conflict, so none claims
    that a changed backup holds the original bytes. D1 and the `seller-connection` delta
    state it.
  - 73 O2: every rollback of a created overlay finishes a stopped guarded removal first,
    whether or not a file is at the path, so a held edit is reported before any success.
  Evidence: `core/storefront` unit `test_connection_rollback.py`, 22 passed, 8 failing
  against `e3af302d2`; `test_connection_interrupted_install.py` passes the new argument,
  and its injected `fsync` failure applies only once the overlay is gone. The round's
  whole-repository checks are recorded under section 6.

## 5. `check`, read-only when run bare

Delivers `check` in both seller CLIs through a checks port, read-only when run bare, with
the check vocabulary and `not_run` for a check not supplied (D9, D11; `seller-connection`,
"Readiness is checked without writing and reported as the storefront's claim", its bare
cases; "A registry write key is verified without a write"). The `--report` write is
section 11's. Touches `core/storefront`, `core/registry-client`, and both seller CLIs.

- [x] 5.1 The checks port in `core_storefront/connection/checks.py`: each check name
  (`payments`, `mediation`, `settlement`, `registry_write`, `endpoint`, `payout`) maps to an
  operation returning its name, `ok`, `failed` or `not_run`, its code and action, and no
  secret; a check not supplied, or not applicable, is `not_run`. The JSON document carries
  every check and a `report` entry, `not_requested` when run bare; exit 1 on any failed
  check. Verify with unit tests of the document, the vocabulary and `not_run`.
  Done: `CheckName`, `CHECK_NAMES` (the document's fixed order), `CheckResult(name,
  status, code, action, definitive, registries)` with `ok`, `failed` and `not_run`
  constructors, `RegistryCheck`, `CheckOperation`, `CheckRun` (`failed`, `result(name)`,
  `document()`), `run_checks(checks, not_applicable=())` and `REPORT_NOT_REQUESTED`. The
  vocabulary, each code stated where it is defined: `ok`; for `not_run`, `not_supplied`,
  `not_applicable`, `input_not_given` and `registry_check_unavailable`; for `failed`,
  `configuration`, `credential`, `key_refused`, `key_not_write_scoped`, `refused` (the
  authority refused the request without judging the credential), `service_error`,
  `unreachable`, `not_ready` and `check_error`. An operation that raises is `failed`
  `check_error` with a fixed action and none of the exception's text; a name that is no
  check's, or an operation answering as another check, raises `ValueError`, the
  composition's mistake; `definitive` is refused on any but a failed result. The document
  is `{"checks": [...], "report": {"status": "not_requested"}}`, each entry `name`,
  `status`, `code` and `action`, `registry_write`'s also `registries`; `definitive` is a
  typed field and is not printed. Outside the plan, the parts both compositions share:
  `not_applicable_checks(installed, takes_payments=)`, the checks a run skips — the
  Payments and Mediation checks (`PAID_CHECKS`) are skipped for an `introductions`
  marker, or with no marker on a storefront taking no Arkhai payments (a storefront with
  no marker judged by its configuration), and apply to a `paid` marker; `payout` applies
  only where the marker's case is `paid` — and `run_storefront_checks(checks,
  installed=, takes_payments=)`, the run both CLIs make with that applicability, which
  fails `payments` and `mediation` as `configuration`, unrun, for a `paid` marker on a
  storefront taking no Arkhai payments, the action saying a paid connection needs Arkhai
  payments configured; `AccessOutcome`, a port the Payments and Mediation kits' access outcomes satisfy
  structurally, with `access_result` mapping a failed step to its code; `combined_result`
  for one check run at several targets; and, in `connection/endpoint.py`,
  `endpoint_check(url, read_health, errors=)`, the `endpoint` operation both CLIs supply
  over their own health reading, which returns the health response — no answer
  (`httpx.TransportError`) `unreachable`; an answer the CLI's client refuses (`errors`),
  or one that is not JSON or not the response's shape (a `status` string and a `checks`
  mapping), `service_error`; anything else raised the runner's `check_error`. `access_result` reports no refusal definitive: the kits'
  outcomes carry the service's code but not its HTTP status, so D2's Payments and
  Mediation rows are left to section 8 (see the section's handoff). Differs from the
  plan: D9's bare `report` entry is `not_requested` "with the report it would send"; the
  report's wire body is the provider's `arkhai.storefront-connection-checks.v1`, which
  sections 7 and 11 add, so the entry is `{"status": "not_requested"}` alone here and the
  report it would send is added with section 11's report.
  Evidence: `core/storefront/tests/unit/test_connection_checks.py`, unit, 54 passed, of
  which 33 are this task's: every check reported in order with `not_requested`; every
  check `not_run` `not_supplied` with none supplied; the paid checks named not applicable
  `not_run` and never called; an entry's four fields; a failed check failing the run with
  every check still run and printed; a raising check `check_error` with a sentinel absent
  from the document; an unknown name and a mismatched answer refused; `definitive` refused
  on `ok`; `not_applicable_checks` for a manual storefront with and without payments (with
  payments, `payout` alone skipped), `paid` with and without payments (nothing skipped)
  and `introductions`; `run_storefront_checks` failing the paid checks as `configuration`
  unrun for a `paid` marker taking no Arkhai payments, and otherwise skipping or running
  `payments` as `not_applicable_checks` says (`paid` with payments, `introductions`, no
  marker without payments);
  each access step's code, never definitive; an access check that passed;
  `combined_result`'s first failure, `ok` and no target; and the endpoint check answered,
  refused a connection and timed out (`unreachable`), refused as an error
  (`service_error`) with a sentinel in the error absent from the result; an answer not
  JSON, not an object, its status not text, its checks not a mapping, or without the
  fields, each `service_error`; and raising outside its errors `check_error` with the
  sentinel absent from the document.
- [x] 5.2 The `registry_write` check: a typed call of section 1's route in
  `core/registry-client`, its 401 and 403 told apart from an unknown route (reported
  `installed`, naming the registry) and from any other failure (D2's table, D3). Verify
  with library integration cases against the composed registry in both write-key modes.
  Amended by section 1: the typed call itself, `check_write_access` on both registry
  clients, landed with the route in 1.2; this task is the check over it and the
  classification of its answers.
  Done: `core_storefront/connection/registry_write.py`: `check_registry_write(keys,
  authorities, client=)`, presenting each non-empty `[registry.auth]` key to its pinned
  registry through `client`, a `RegistryClientFactory` `(url, key, trust) ->
  SyncRegistryClient`, which `seller_registry_clients(signer, transport=, timeout=)`
  builds signed as the storefront in the `seller` role (10 seconds per registry,
  `REGISTRY_CHECK_TIMEOUT_SECONDS`); and `classify_write_access(registry, check) ->
  RegistryCheck`: granted `ok` with the registry's `write_key_required`; a refusal is
  definitive only where the registry states it judged the key, by its body code — 401
  `key_refused` `failed` `key_refused`, 403 `key_not_write_scoped` `failed`
  `key_not_write_scoped`; every other 401 or 403, the request admission's refusal of the
  request's proof, clock, role or principal (and a key code under the other status),
  `failed` `refused`, not definitive, its action naming the status and the storefront's
  signing identity, clock and role; 404 or 405 `not_run` `registry_check_unavailable`,
  its action naming the registry and saying its key is installed and cannot be verified
  there; any other status, an answer failing its signature (the client's 502) included,
  `failed` `service_error`; any httpx error `failed` `unreachable`; each action names the
  registry, never the key or the answer's text. A key for a registry
  `[registry.authorities]` does not pin fails as `configuration`, unsent. The check is
  `failed` when any registry's is, else `not_run` when any is, else `ok`; when any
  failure is definitive the check is definitive with that failure's code, else its code
  is the first failure's (or the first `not_run`'s), and its action every registry's
  joined, led by the registry whose answer gives the code; with no key it is `not_run`
  `not_applicable`. Outside the plan, so
  the key's refusal is the registry's word and not the status alone: section 1's route,
  and the write rule's judgement of a key it shares with ordinary writes, now answer
  each key refusal with a body code beside the unchanged `detail` — `key_refused` for an
  unknown or revoked key (401), `key_not_write_scoped` for a read key (403),
  `key_required` for a check presenting none (401) — through `admission.KeyRefused` and
  its handler `key_refused_response` in `core/registry`, the codes `RegistryRefusalCode`
  members; `core/registry-client` gains `KEY_REFUSED`, `KEY_NOT_WRITE_SCOPED` and
  `KEY_REQUIRED` beside `ADMISSION_REQUIRED`, and `RegistryClientError.code`, the code a
  refusal's body states or `None`. An ordinary gated write's key refusal gains the same
  code; its status and `detail` are unchanged. Placement: the cases run in
  `core/storefront`, which takes `arkhai-core-registry>=0.11.0` as a development
  dependency to compose the registry in process, as `core/buyer` does; a dev group is
  outside `make check-architecture`'s layer rule, and the check itself imports only the
  registry client. Its runtime floor on `arkhai-core-registry-client` rises to
  `>=0.17.0`, the first with `check_write_access`; `make lock` relocked.
  Evidence: `core/storefront/tests/integration/test_connection_registry_write.py`,
  library integration, 13 passed, the registry's served application over a SQLite
  database its chain migrated, its admission core bound as startup binds it (the replay
  store over its own engine, the configured account issuers) and its earlier binding
  restored after each case, reached through the production client over a synchronous
  transport to it, the keys minted and revoked through its administrator key routes. Six
  cases in each write-key mode: a write key `ok` with the mode it runs in; an unknown, a
  revoked and a read key each `failed` definitively with their codes; a request whose
  signature was altered in transit refused 401 by the real admission, and one signed in
  the `buyer` role refused 403 by it, each `failed` `refused`, not definitive — the
  registry named and the key absent from the result's JSON and `repr` in each refusal.
  Each refusal's action also names the registry.
  Once, since that registry reads no write-key mode: a registry serving no check,
  answered by the admission core's own signed 404, `not_run`
  `registry_check_unavailable` naming it. Differs from the plan: the registry's key
  refusals now carry a body `code` — `key_refused`, `key_not_write_scoped`,
  `key_required` — ordinary gated writes' too, status and `detail` unchanged; only a
  refusal carrying one of the first two is definitive, so an admission-level 401 or 403
  is not. That is narrower than D2's table and the `seller-connection` delta's "the
  write-key check's 401 or 403", and the `registry-discovery` delta and
  `openspec/specs/registry-discovery/architecture.md` do not yet describe the codes,
  which closeout's promotion of D3 must carry. The registry serving no check is the
  admission core over the listing validation route alone, since the served
  application's included routes cannot be removed for one case; not exercised on
  PostgreSQL. Unit, in `tests/unit/test_connection_checks.py`, its 21 other cases: each
  answer classified (401 `key_refused` and 403 `key_not_write_scoped` definitive; an
  admission 401 and 403 stating no key code, a key code under the other status and
  `key_required` each `refused`; 404 `operation_not_served`, 405, 429, 500 and the
  client's 502), a transport error, a granted key's mode, no key, an unpinned key unsent,
  each key presented to its own registry, a key whose URL has a trailing slash found by
  the pin lookup's normalization (the test's client factory strips the slash itself, so
  the client's own path is not exercised), a definitive refusal beside an unavailable
  check with the sentinel key absent from the result's JSON and `repr`, a definitive
  refusal after an earlier unreachable registry giving the check's code and leading its
  action, the first failure's code with no definitive one, an unavailable check beside a
  granted one, and the production client
  refusing an unsigned answer as `service_error` with the sentinel absent from its JSON.
  In `core/registry`: `tests/integration/test_write_access_check.py` and
  `test_write_admission.py` assert each key refusal's body with its code, and a new case
  shows a check signed in the `buyer` role refused 403 by the admission with no code,
  logging no write line and writing nothing. In `core/registry-client`,
  `tests/test_auth.py`: `RegistryClientError.code` for a stated code, a `detail` alone, a
  code that is not a name, a body that is no object, and one that is no JSON.
- [x] 5.3 Register `check` in `market-storefront`
  (`domains/vms/storefront/src/market_storefront/cli.py`) and `bare-metal-storefront`
  (`arkhai_bare_metal_storefront/cli.py`), each composition supplying the adapters over
  the calls its CLI already makes — the Payments and Mediation access checks, the
  settlement preflight, the endpoint's reachability — and payout status as `not_run` until
  section 9. Verify with application integration cases in both CLIs: an `introductions`
  storefront's `payments`, `mediation` and `payout` `not_run`; a refused Payments check
  exiting 1 with no credential printed; a composition supplying no Mediation check
  reporting it `not_run`; and nothing written anywhere.
  Done: `check` in each CLI's `cli.py`, with `--account`, the payee account the Payments
  check reads, and `--storefront-url`, the endpoint checked, defaulting as `status` does
  (bare metal's configured `base_url`; the VM's `base_url` from `storefront.toml`, else
  `http://localhost:8001`); without `--account` the Payments check is `not_run`
  `input_not_given`, a malformed one a usage error, exit 2, before anything is sent. It
  prints the document indented and exits 1 when the run failed; a configuration that does
  not validate — bare metal's settings, or the VM's `[StorefrontConnection]` — is a usage
  error, exit 2, before any check. Input choice: `check` reads the storefront's
  configuration as `check-payments` does — bare metal's fixed files, the VM's settings
  with the root `--config` — not `--config` and `--secrets-file` through
  `StorefrontLayers` (see the handoff). Each CLI's supplied checks are its
  `check_operations(...)`, the mapping `check` runs, and beside `payments_transport` and
  `mediation_transport` the new factories `registry_transport` and
  `storefront_transport` (and bare metal's `mediation_transport`): `payments` over
  `check_configured_payments_access`; `mediation`, the access check over
  `check_configured_mediation_access` at each origin an `arkhai.mediation.v1`
  `[[DisputeCredential]]` names, read as each storefront's server reads them (bare metal's
  through `dispute_config` over its settings, as its runtime does), none or unreadable
  `failed` `configuration`; `registry_write` over 5.2 with `[registry.auth]`, the pinned
  authorities and the storefront's signer, resolved only when a key is held, a
  configuration or identity that cannot be read `failed` `configuration`; and `endpoint`,
  5.1's `endpoint_check` over `GET /health` through `SyncStorefrontClient` unsigned.
  `registry_write`'s configuration failure includes an `OSError`; the credential loader
  itself already refuses a missing or unreadable file as a `ValueError`, which is what the
  cases below exercise. Each CLI runs its checks through `run_storefront_checks`. The
  VM also supplies `settlement`, `settlement status`'s preflight — `_readiness` in
  `groups/settlement.py` is now the public `settlement_readiness`, and its unit tests name
  it — `ok` with every enabled mechanism ready, `not_ready` naming each unready one and
  its blocker codes, `not_applicable` with none enabled, and a section that does not
  resolve `configuration`. Differs from the plan, for the owner: bare metal supplies no
  `settlement` check, its settlement preflight reading the runtime's settlement
  composition over the storefront's database, which `check` does not open; so it is
  `not_supplied` there. Neither supplies `payout` (section 9): it is `not_supplied` for a
  `paid` connection and `not_applicable` otherwise. The paid checks are skipped by
  `not_applicable_checks`, a section that does not validate counted as taking payments so
  the Payments check reports it. Evidence: application integration, the command run in
  process through `CliRunner`, only its transport factories replaced, a signing registry
  double answering the check as the pinned registry signs (verifying the request's
  signature and bearer), the mediation client's transport answering the respondent
  listing, and `GET /health` answered as the storefront's health route, recorded by the
  URL reached; every case asserts every request each service received against the
  requests expected (Mediation's being its one `GET /respondent`), and every case run
  through the command a watched tree unchanged, path by path, mode and bytes. In both
  CLIs' cases `HOME`, `XDG_DATA_HOME`, `XDG_STATE_HOME` and `XDG_CACHE_HOME` point at
  directories inside the watched tree, beside the `XDG_CONFIG_HOME` the configuration is
  read from, so "nothing written" is shown over that tree: the home and XDG directories,
  the configuration files and the credential file (and bare metal's database path). Bare
  metal's `tests/integration/test_check_command.py`, 19 passed, its configuration files
  under a temporary `XDG_CONFIG_HOME` with the registry key, the Payments key, the dispute
  credential and the marker in the overlay; the watched tree is the temporary directory
  holding those files, the credential file and the database path the configuration
  names: an `introductions` storefront with payments configured, `payments`, `mediation`
  and `payout` `not_applicable`, `settlement` `not_supplied`, nothing sent to Payments or
  Mediation, exit 0; a `paid` storefront, every supplied check `ok`, `settlement` and
  `payout` `not_supplied`; a storefront configured by hand for payments, `payments` and
  `mediation` `ok` and `payout` `not_applicable`; a composition supplying no Mediation
  check — the CLI's own `check_operations` without `mediation`, run by `run_checks` —
  reporting it `not_run` `not_supplied`, nothing sent to Mediation; paid checks with no
  dispute credential, `mediation` alone `failed` `configuration`, exit 1; a `paid`
  storefront's Payments refusal (403), `payments` alone `failed` `refused`, exit 1, no key
  in the output; a registry's `key_refused` 401, `key_not_write_scoped` 403 and an
  admission 401 with no code, `failed` `key_refused`, `key_not_write_scoped` and `refused`,
  each naming the registry, exit 1; an endpoint with no answer `unreachable`, and one
  answering 503, 200 with a body that is not JSON, a JSON array, or a status that is not
  text, each `service_error`, naming the configured `base_url`, exit 1; `--storefront-url`
  naming the endpoint reached; a `paid` marker with no Arkhai payments, `payments` and
  `mediation` alone `failed` `configuration`, nothing sent to either, exit 1; a credential
  file removed, `registry_write` alone `failed` `configuration`, nothing sent to the
  registry, exit 1; a malformed `--account`, exit 2, nothing sent; and a
  marker whose case does not validate, exit 2, nothing sent. The VM's
  `tests/integration/test_check_command.py`, 15 passed, its sections replaced in memory on
  the settings object the command reads, its credential a file, and a real
  `storefront.toml` stating `base_url` under a temporary `XDG_CONFIG_HOME`; the watched
  tree is the temporary directory holding that file and the credential file, no file
  holding the in-memory sections: the `introductions` case, `settlement` `ok` over contact
  exchange and Arkhai payments; a `paid` storefront with every supplied check `ok` and
  `payout` `not_supplied`; the Payments refusal, `payments` alone failed, exit 1, no key
  printed; a settlement section that does not resolve, `settlement` alone `failed`
  `configuration` (Mediation `ok`, Payments `input_not_given`), exit 1; no `--account`
  `input_not_given`, nothing sent to Payments; the same five endpoint answers, exit 1;
  without `--storefront-url` the `storefront.toml` `base_url` reached; a malformed
  `--account`, exit 2, nothing sent; a `[StorefrontConnection]` that does not validate,
  exit 2, nothing sent; a `paid` marker with no Arkhai payments, `payments` and
  `mediation` alone `failed` `configuration`; and a credential file removed,
  `registry_write` alone `failed` `configuration`, the registry sent nothing. Secrets: every
  case of both that runs the command asserts the Payments, Mediation and registry keys
  absent from its output.
  Full suites: `core/storefront` 499, `core/registry-client` 179, `core/registry` 422
  unit and 412 integration (388 PostgreSQL cases skipped, no server here), bare metal 836,
  the VM storefront 1176 unit and 791 integration passed; `make check-architecture`
  passed. The `core/registry-client`, `core/registry`, `core/storefront` and bare-metal
  storefront wheels were rebuilt; no dependency changed beyond 5.2's.
  The registry write-key check's signed request is claimed in the registry's replay
  store, a row, which the registry's own snapshot excludes, so "writes nothing at any
  authority" holds of the registry's state but for that replay claim.
  Handoff for section 8: `check` reads configuration as `check-payments` does today, not
  through `--config`/`--secrets-file` and `StorefrontLayers`, which D1 gives `check` too:
  the VM's settlement preflight, its Payments, Mediation and registry readers and its
  signer all read the settings object loaded at import, so explicit layers mean threading
  a source through each. Section 8, which adds the explicit inputs to `connect`, gives
  them to `check` as well. `CheckResult.definitive` is set only by `registry_write`: the
  Payments and Mediation outcomes carry no HTTP status (`PaymentsAccessOutcome` and
  `MediationAccessOutcome` keep the service's `code`, the status only in their `detail`
  text), so D2's definitive Payments or Mediation refusal needs the kits to expose it;
  `access_result` is where the classification belongs once they do. `connect verify` also
  needs the payee account the Payments check reads, which `check` takes as `--account`
  and the configuration does not name in one place (each `[pricing]` clause's
  `mechanism_input.payee_account`). Bare metal's commands, `check` among them, refuse a
  configuration that does not validate as a usage error, but a configuration file that
  is not TOML reaches them as the loader's own `TOMLDecodeError`, exit 1 with a
  traceback; that predates this change.
  Corrected by 5.5 and 5.6: `check` reads the named files, not the fixed ones; bare metal
  supplies `settlement`; and the VM endpoint defaults to the resolved `base_url`.
- [x] 5.4 Verify the section: 5.1–5.3's suites pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none; the existing `check-payments` and `check-mediation` commands are
  unchanged.
  Done: `make test` in `core/storefront` (499), `core/registry-client` (179),
  `core/registry` (422 unit, 412 integration), bare metal (836) and the VM storefront
  (1176 unit, 791 integration) passed, and `make check-architecture`; `change-workflow run
  pre-commit connect-compute-storefront-cli --base origin/dev`: the relock, the packaging
  check, the whole of `make test` (the registry's PostgreSQL variants among it) and the
  workflow's default checks passed, strict validation among them; `check-citations` failed
  only for running under `/bin/sh`, and run with the workflow's Python reports every
  citation resolving. Two fresh-context checks ran; what they found is fixed in the notes
  above, but for points left to the owner and to later sections: the registry-discovery
  delta and D2's table not yet stating the key-refusal codes, bare metal's `settlement`
  check `not_supplied`, `--account` as the Payments check's input, which neither D9 nor the
  delta names, and the adapters both CLIs carry alike, which D11 leaves to review.

  Fixed after the implementation review of `5627779ec`:
  - 50 F3: the refusal codes are stated in D3, D2's table and the `seller-connection` and
    `registry-discovery` deltas, with `check --account` in D9 and the delta; a case where
    the request reaches the registry outside its clock window joins the signature and role
    cases, refused as not definitive.
  - 48 O7: the registry check passes only on `granted` true and `scope` `write`, and the
    client refuses a `granted` that is not a boolean; the endpoint check reads the health
    body as answered (`get_health_body`) and requires `status` and `checks`. `get_health`
    is unchanged.
  - 50 F5 and 48 O9: `check_each_mediation_access` in `kit/arkhai-mediation` checks each
    Mediation credential on its own, naming a refused authority by account and record key;
    both CLIs call it. `check-mediation` is unchanged.
  Evidence: `core/storefront` as above (checks 6 new cases failing against `5627779ec`),
  `kit/arkhai-mediation` unit 143 passed (does not import against `5627779ec`),
  `core/storefront-client` 151 and `core/registry-client` 179 passed. The clock-refusal
  case passes at both commits: it adds coverage of behaviour already there. The round's
  whole-repository checks are recorded under section 6.

  Fixed after the implementation review of `e3af302d2`:
  - 73 O4: a Mediation binding that more than one `[[DisputeCredential]]` states (one
    interface, origin, account and record key) is one `failed` configuration outcome,
    named by those public fields, with no request under any of its credentials; distinct
    bindings at one origin are still checked each. D's context and the
    `seller-connection` delta state it.
  Evidence: `kit/arkhai-mediation` unit `test_access_check.py`, in the project's 145
  passed, 2 failing against `e3af302d2`; `core/storefront` unit
  `test_connection_checks.py`, a `granted` stated as text, failing against `e3af302d2`
  with the rebuilt registry client, where it answered `ok`. The round's whole-repository
  checks are recorded under section 6.

- [x] 5.5 Give `check`, in both storefronts' CLIs, the explicit inputs D1 names:
  `--config`, `--secrets-file` and `--credential-file` (by default the configuration's
  `[Identity] credential_file`), read through `check_connection_inputs` and the
  explicit-layers resolution, so `check` judges the operator's own files. Verify at
  application integration that a run over named files writes nothing.
  Done: both `check` commands require `--config` and `--secrets-file`, take
  `--credential-file`, and resolve them over the packaged defaults and the environment;
  unreadable inputs exit 2 before any check. `check_connection_inputs(read_only=True)` asks
  no write access and ignores other operations, and requires the overlay to exist;
  `check_layer_files` runs before resolution. For every command using the inputs check, a
  file the loader would not read as named is refused: another suffix (case included), `*`,
  `?` or `[` in the path (the loader expands them), or a `.local` sibling (the loader reads
  it over the file). Each CLI names the path settings it reads; core's
  `configured_path_settings` only matches patterns. The endpoint is `--storefront-url`,
  else the resolved `base_url`, packaged default included (8000, where the VM command fell
  back to 8001). The VM command loads its import-time settings inside `named_layers`, so the
  fixed files are never read, and refuses the root `--config`. D9 and the
  `seller-connection` delta state the behaviour. Judged by `settlement`, not refused up
  front: bare metal's `db_path`, so a run without the database still reports every check.
  Evidence: application integration, `tests/integration/test_check_command.py` through
  `CliRunner` with doubles only at the command's transport factories: bare metal 34 passed,
  VM 24 passed, one VM case in a process of its own; the watched tree (files, modes, bytes
  and modification times) is unchanged. Unit: `core/storefront`
  `test_connection_inputs.py` and `test_connection_checks.py`. Full suites:
  `core/storefront` 566, bare metal 852, VM 1176 unit (1 skipped) and 801 integration
  (3 skipped). `test-before` at 27581b4aa: bare metal's file 33 failed, VM's 21 failed and
  2 passed (`TEST_BEFORE_DIST=dist`), core's inputs file does not import.
- [x] 5.6 Supply bare metal's `settlement` check: a preflight that reads the storefront's
  database and writes nothing to it, the no-write guarantee mandatory, with the VM
  storefront's codes. Verify at application integration that the database and its
  directory are unchanged by a run.
  Done: `settlement_preflight.py` composes the settlement root as the runtime does, through
  `settlement_inputs.py`, which the runtime now uses too, with no chain client, probe or
  registry read. From the database, read-only, it takes the migration state and, with
  contact exchange configured, whether the custody keyset holds every stored contact's key
  (`check_custody_keys`, new in `arkhai-kit-contact-exchange-storefront` 0.2.0, both
  storefronts' pins moved, `make lock`). Either failure, or a composition refused, is
  `configuration`; an unready mechanism is `not_ready`; none enabled is `not_applicable`
  (core's `settlement_result`, which the VM check uses too). The CLI imports the preflight
  inside the check, since two existing tests require the other commands to load no database
  module. Evidence: application integration in the same bare-metal file over a database the
  storefront's chain migrated: ready, not ready, none enabled, absent (none created),
  behind, custody key held and missing, Alkahest inputs with no section, and a writer
  holding the lock; the database and its directory unchanged in each. Library integration:
  `kit/contact-exchange-storefront` `test_custody_loops.py`, 132 passed in the project; it
  does not import at 27581b4aa. `make check-architecture` passed.
  Deferred, unowned by a task: the VM `settlement` check reads no database, as
  `settlement status` reads none, so it passes a VM storefront whose database is not
  migrated or whose custody keyset cannot open its contacts, which startup refuses. D9
  gives `check` the settlement preflight, which for VM is that command's, and 5.6 asks the
  database reading of bare metal alone. Neither storefront's preflight
  probes a chain.
  End-to-end: none runs `check`; no scenario is added.

  Round checks for 5.5 and 5.6: `change-workflow run pre-commit --base origin/dev` under the
  coordinator's heavy lock: `after-functional-change` and `pre-commit-functional`
  (`check-packaging`; `make test`) passed, and strict OpenSpec validation. It reports failed:
  its `make check-repository` fails at `citations` alone, the engine dropping `MAKEFLAGS` so
  the installed launcher runs under `/bin/sh`. `make check-repository` run directly with the
  workflow's own Python as `CHANGE_WORKFLOW_PYTHON` passed all eight checks. Fresh-context
  compliance checks, the last reading every listed guidance file, found the fixed-file
  reads, the loader's `.local`, suffix and pattern cases, and test claims fixed above.

  Fixed after the implementation review of `18aea82a`:
  - 90 O1: a path setting, the VM `base_url` and `credential_file` stated as anything but
    text are refused by name, and any other configuration that does not resolve exits 2 with
    no value or traceback, in both storefronts.
  - 90 O2: named-layer resolution refuses every loader control, as an environment variable
    (bare, under the storefront's prefix, or under `DYNACONF_`, which the loader always reads)
    or a top-level key of a named file; an `@read_file` value, escaped or not, in either; and a
    `dynaconf_hooks.py` beside a named file (found in triage), which the loader would execute.
    Controls are refused by their `_FOR_DYNACONF` naming, with `_OTHER_CONTROLS`, rather than
    one by one: the projects lock `dynaconf` 3.2.13, 3.3.2 and 3.3.5, and repeated compliance
    checks kept finding further names that changed what was read. The running storefront's
    loading is unchanged.
  - 92 F1, 90 O3: a `{ZEROTIER_IP}` `base_url` with no `--storefront-url` is `endpoint`
    `not_run` `input_not_given`; the VM `BASE_URL_OVERRIDE` is resolved when first read.
  - 90 O4: bare metal's preflight reads the database header and opens only a
    rollback-journal database.
  - 90 O5 / 92 F2: the VM database reading is an unowned row of the change index; VM `check`
    is no evidence that a VM storefront will start.
  Evidence: unit, `kit/config` 372 passed and `core/storefront` 571; application
  integration, bare metal's `check` file 43 passed and VM's with its config, publication
  wiring and listings cases 138 (the last four fixes to `kit/config`'s refusal verified by
  its suite). The new cases fail against `18aea82a` (`test-before`, wheels rebuilt).
  `change-workflow run pre-commit --base origin/dev`: `after-functional-change` and
  `pre-commit-functional` (`check-packaging`; `make test`) passed, and strict OpenSpec
  validation. It reports failed: its `make check-repository` fails at `citations` alone, the
  launcher run under `/bin/sh` as before; run directly with the workflow's own Python as
  `CHANGE_WORKFLOW_PYTHON`, all eight checks passed. Fresh-context compliance checks, one
  reading all 91 listed guidance files, found the `DYNACONF_` prefix, controls stated in a
  named file, spellings of `@read_file`, and overstated documents and tests, all fixed; the
  last found none. `make test-seller-stack` was not run.

## 6. The VM Compose stack's secret overlay

> **Retired by the merge of `dev` (2027-01-01).** `dev` retired the operator Compose
> stacks in favour of the charts, so the VM Compose stack this section delivered
> into, its static configuration test and its seller-stack tests and Make target are
> deleted. The committed `storefront.secrets.toml.example` stays. The notes below
> record what was built. The triage of review 151 (F2) amended the design, the proposal
> and the later tasks: the chart is the only operator deployment.

Delivers the secret overlay's read-only mount for the VM Compose seller's storefront, from
a gitignored copy of a committed `.example` (D1, D14). Touches seller.yml, the
stack's configuration directory and `.gitignore`.

- [x] 6.1 Commit `storefront.secrets.toml.example` beside the stack's configuration,
  naming every field the overlay may hold, with no value; gitignore its copy; mount the
  copy read-only at `/etc/arkhai/storefront.secrets.toml` in seller.yml through a
  long-form bind with `create_host_path: false`, its source a variable that must be set
  (`${SELLER_SECRETS_FILE:?…}`, as `SELLER_IDENTITY_CREDENTIAL_FILE` is), so a missing
  variable or file refuses the stack's start naming it and never mounts an empty
  directory. Verify with a static configuration test rendering `docker compose config`:
  the mount is read-only, a missing variable is refused naming it, and the `.example`
  holds no value.
  Done: `storefront.secrets.toml.example` at the repository root, beside
  the registry's example environment file, since the stack's own configuration,
  `config.seller.toml`, is an operator's file there (`../config.seller.toml` from
  the Compose directory) with no committed example; its copy, `/storefront.secrets.toml`, is
  gitignored. Every field is commented out with an empty value, so the file parses as an
  empty document: `[registry.auth]`, `[Wallet] private_key`, `[Settlement.arkhai_payments]
  api_key`, `[[DisputeCredential]]` with its four binding fields, `api_key` and
  `ca_bundle_path`, and `[StorefrontConnection.installed]`'s `connection`, `case` and
  `owns`; beyond the plan, the VM storefront's other secret-marked settings,
  `[introduction_custody] keyset`, with the Tinkey command that makes one (the
  repository has no keyset command of its own), and a `[Delivery.<sink name>]`'s
  `password`, `url`, `headers` and `urls`. Its header gives the copy's owner and mode,
  uid 1000 (the image's `appuser`) at 0600, and `ca_bundle_path`'s note says the stack
  mounts no CA bundle, so using one needs a read-only bind of it into the container,
  named by its path there. The image sets `XDG_CONFIG_HOME=/etc`, so the mount at
  `/etc/arkhai/storefront.secrets.toml` is the overlay the loader layers last. The
  stack's header documents the file and `SELLER_SECRETS_FILE`. Until the seller
  quickstart is updated in section 12, its bring-up command, which sets no
  `SELLER_SECRETS_FILE`, is refused for want of it, as D14 accepts. Evidence:
  test_seller_compose.py, static configuration (`docker compose config`
  and `tomllib`), 4 passed through `make test-release-tooling TESTS=…`: the overlay a
  read-only bind of `SELLER_SECRETS_FILE`'s file at the target; `create_host_path` false,
  shown by reading the committed YAML, since the render leaves the key out whether it is
  false or unset; a render without the variable refused naming it and the `.example`;
  the `.example` an empty document; and each field it names empty once uncommented, the
  fields checked against the test's own list of the settings the storefront marks
  secret as of now, so a setting newly marked secret does not fail it. Of "a missing
  variable or file refuses the stack's start", the variable half is this test's; the
  file half is 6.2's gated second case, run locally only, as the unowned row in
  `openspec/changes/README.md` records. The whole scripts suite: 1548 passed, 1 skipped.
- [x] 6.2 Verify the stack's storefront reads the mounted overlay: an integration case
  starting the stack's storefront service alone, with a synthetic overlay holding an
  installed marker and the stack's other services absent or doubled, reads its status
  through the administrator client and finds the connection id. It starts no VM.
  Done: test_seller_stack_secret_overlay.py,
  in a directory of its own among the integration tests, gated as
  the real-frp tests are: its `conftest.py` takes the image from `SELLER_STACK_IMAGE`,
  which nothing defaults, and skips without it, Docker or the image, and
  `SELLER_STACK_REQUIRED=1`, set by `make test-seller-stack` (root and the storefront's
  Makefile), turns each skip into a failure and fails a run in which any test skipped or
  none ran. It runs seller.yml's `seller-storefront` with its volume's init
  container, under a project of its own, provisioning never started, from public
  configuration, a credential and an overlay it generates, every dependency a refused
  loopback port. A test override replaces only the image, the published port (a loopback
  port Compose chooses, read back with `docker compose port`) and the ZeroTier device and
  capabilities, which this host lacks; every mount is the stack's. Its status, read
  through `StorefrontClient` signed as the administrator the configuration lists, names
  the connection the overlay's marker holds. A second case, beyond the plan: a
  `SELLER_SECRETS_FILE` naming no file refuses `up`, naming the path, and creates nothing
  there. Each case takes its project down with `down -v`. No CI gate builds the image, an
  unowned row in `openspec/changes/README.md`. Evidence: external-process integration (it
  starts Docker Compose and the storefront's container), `make test-seller-stack
  SELLER_STACK_IMAGE=arkhai:storefront-connect-compute-storefront-cli`, 2 passed; the
  target without `SELLER_STACK_IMAGE` fails, naming it, and the directory run bare skips
  both. Run once from this branch's image against a temporary copy of
  seller.yml without the overlay's mount, outside the worktree, the status case
  fails at its connection assertion: the marker reaches the storefront only through the
  mount. The evidence image was built with the legacy builder from this checkout's
  wheelhouse (`make dist-release-set`) by a copy of the Dockerfile without its BuildKit
  cache mount, since this host's Docker has no buildx and `make build-storefront` fails
  on that mount. The VM storefront's `make test-integration`, which no longer holds it:
  791 passed.
- [x] 6.3 Verify the section: 6.1–6.2's tests pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none; the pipeline's lanes do not run seller.yml.
  Done: `make test-release-tooling TESTS=test_seller_compose.py`, 4 passed;
  `make test-seller-stack SELLER_STACK_IMAGE=arkhai:storefront-connect-compute-storefront-cli`,
  2 passed, locally only; `change-workflow run pre-commit connect-compute-storefront-cli
  --base origin/dev`: the relock, the packaging check, the whole of `make test` and the
  workflow's default checks passed, strict validation among them; `check-citations` failed
  only for running under `/bin/sh`, and run with the workflow's Python reports every
  citation resolving. Two points are the owner's: the gated `tests/seller_stack/` directory
  is not yet named in `test-placement.md` or `TESTING.md`, and no CI gate builds the image
  its tests need (the unowned row).

  Fixed after the implementation review of `5627779ec`:
  - 50 F2: the VM Compose seller's overlay lives in `seller-secrets/`, private to the
    seller, uid 1000 at 0700. The running service mounts the overlay file alone read-only;
    a one-off `run` mounts the directory writable (D1, the stack's header). A seller-stack
    case writes the overlay, backup and state record there through the library's write
    functions from a one-off container, finds them on the host, and finds the storefront
    reporting the replaced connection after a restart.
  - 48 O5: Git ignores `seller-secrets/`, the root overlay, and each file a command keeps
    beside an overlay wherever it is; the root build context leaves out `seller-secrets`
    and the root overlay's files (`scripts/tests/test_secret_overlay_ignores.py`, `git check-ignore`).
  - 50 F1: the seller quickstart's bring-up creates the directory and overlay and sets
    `SELLER_SECRETS_FILE`; 12.1 keeps the connection procedures.
  - 50 F6 and 48 O13: the stack tests are external-process integration tests at
    the seller_stack integration tests (`test-levels.md`,
    "Integration tests"; `testing-python.md`, "Test layout"; `test-placement.md`, "Test
    file layout"), skipped in the default suite without Docker and the image, and required
    by `make test-seller-stack`, which fails a skip. No CI job builds the image; the
    unowned row stands.
  Evidence: the storefront image built from the round's wheels with Buildx
  (`arkhai:storefront-connect-compute-storefront-cli`) and `make test-seller-stack`
  against it, external-process integration, 3 passed, none skipped; `scripts/tests` ignore
  and Compose files, 27 passed (the ignore file, 19 failing against `5627779ec`).

  Round checks for those fixes, under each section:
  - `change-workflow run after-functional-change`: passed; the lockfiles moved with
    `arkhai-kit-arkhai-mediation` 0.5.0.
  - `change-workflow run pre-commit`: `after-functional-change` passed;
    `pre-commit-functional` passed (`check-packaging`; `make test` passed, the scripts
    suite 1571 passed, 1 skipped). Its `check-repository` failed: the engine drops
    `MAKEFLAGS`, so `check-citations` ran the installed launcher with `/bin/sh`, and
    `history wording` and one stale path in 6.2's note were real findings, both fixed.
    `make check-repository` then run directly with the workflow's own Python as
    `CHANGE_WORKFLOW_PYTHON` passed all eight checks, and
    `openspec validate --strict` passed in the pre-commit run. The full suites were not
    rerun for those two edits, a test docstring and this file.
  - A fresh-context compliance check of the diff against `5627779ec` found no blocking
    violation and six points. Fixed: the migration backup and the root overlay's files
    left out of Git and the build context, a changed backup beside original bytes, the
    conflict's wording for a created overlay, the delta scenario's wording, the Mediation
    kit README, and two docstrings' wrapping. Its sixth, unfilled evidence, is these
    notes.

  Fixed after the implementation review of `e3af302d2`:
  - 77 F2: the indexer quickstart's co-deployed note links the seller quickstart's
    bring-up instead of listing part of what the seller stack needs. Documentation only,
    outside the sections' files.

  Round checks for those fixes, under each section:
  - `change-workflow run pre-commit` with `--base origin/dev`: `after-functional-change`
    passed; `pre-commit-functional` passed (`check-packaging`; `make test`, whose local
    run skips the seller-stack image tests). Its last command, `make check-repository`,
    failed at `check-citations` alone: the engine drops `MAKEFLAGS`, so the installed
    launcher ran under `/bin/sh`. `make check-repository` then run directly with the
    workflow's own Python as `CHANGE_WORKFLOW_PYTHON` passed all eight checks, and
    `openspec validate --strict` passed in the pre-commit run.
  - `make build-storefront` from the fixed tree, then `make test-seller-stack` against
    that image (external-process integration): 3 passed, none skipped.
  - A fresh-context compliance check of the diff found one defect, a conflict for a
    missing overlay beside a changed backup saying the backup held the original, fixed
    with a unit case, and one docstring's wrapping, also fixed.

## 6a. The payout probe's settings

Delivers `[StorefrontConnection]` with no clock margin, its probe interval and step budget
meaning what D7 gives them, and both storefronts refusing to start on a `paid` connection
whose schedule could never renew a payout status (D7, D14, D16; `settlement-configuration`'s
"A payout status is trusted only inside its window under proven clock bounds", its schedule
and its "no setting MUST state a clock margin"). Touches `core/storefront`, both storefronts'
settings and their values-schema tests, and the three charts' generated values schemas. It
corrects 2.1, whose record stands. Nothing reads the settings but this refusal until
section 9.

- [x] 6a.1 Remove `payout_clock_margin_seconds` from `StorefrontConnectionConfig`
  (`core/storefront/src/core_storefront/connection_config.py`) and the module docstring's
  mention of a margin, with no number, alias or refusal in its place: no release carried it
  (D14), and the section ignores a key it does not read. State beside the two settings what
  they mean: `payout_probe_interval_seconds` (30), the time between the starts of two probe
  steps, and `payout_probe_timeout_seconds` (10), one step's whole budget, its document fetch,
  status request and retries included. Verify: `core/storefront/tests/unit/test_connection_config.py`,
  unit: both defaults, each read in any case, each non-positive value refused naming its
  setting, a stated margin ignored as any unread key is, and the model holding no field for
  one.
  Done: the field and the docstring's mention of a margin are removed, and the two settings'
  meanings stated beside them. Evidence: `core/storefront` unit `test_connection_config.py`,
  among them a stated margin ignored and no model field holding one. The keys are also read
  in upper and mixed case there.
- [x] 6a.2 Refuse a schedule that can renew nothing: one function in `connection_config.py`
  taking an interval and a budget, which refuses where their sum is 60 seconds or more, the
  longest a payout status lives, naming both settings and no value, so that a later `paid`
  `connect` asks the same function before any marker exists. The section's reading applies it
  only where the installed marker's case is `paid`; with no marker, or an `introductions`
  one, the settings are read by nothing and refuse nothing. Verify: unit, in the same file,
  sums just under, at and over 60 for a `paid` marker, 50 and 10 among them, and the same
  schedules accepted for `introductions` and no marker; application integration through each
  storefront's real startup, `tests/integration/test_storefront_connection_status.py` in
  both: a `paid` marker with an interval of 50 and a budget of 10 refuses startup naming both
  settings, before any database, loop or container, and the same schedule with an
  `introductions` marker starts; and, in each `tests/integration/test_check_command.py`,
  `check` over such a `paid` file exits 2 naming both settings and no value, sending nothing.
  Done: `require_renewable_payout_schedule` in `connection_config.py`, with
  `PAYOUT_STATUS_LIFETIME_SECONDS`, raises `StorefrontConnectionConfigError` naming both
  settings. The section applies it in a model validator for a `paid` marker, not in
  `storefront_connection_config`: bare metal's settings validate the model directly and
  never call that reader. Evidence: unit, the same file (sums under, at and over 60 for
  `paid`; the same refused schedules accepted for `introductions` and no marker). Application
  integration, both storefronts' `test_storefront_connection_status.py`: the refusal through
  the real lifespan with no database created, VM with no container or loop and bare metal
  with no runtime built, and an `introductions` storefront starting on the same schedule.
  Both `test_check_command.py`: exit 2 naming both settings and neither value, nothing sent
  and the files unchanged. `test-before` at 723dbc17 (`dist-arkhai-core-storefront`): each
  new paid-schedule case fails there as an assertion; the unit file fails at collection,
  importing the new function.
- [x] 6a.3 Regenerate the storefront, bare-metal storefront and umbrella charts' values
  schemas with `make helm-values-schema` and amend both drift tests' expectations
  (`domains/vms/storefront/tests/unit/test_values_schema.py`,
  `domains/bare_metal/storefront/tests/test_values_schema.py`): the closed section offers no
  margin key, so a chart's values refuse one. The schedule's refusal stays the service's
  ([`helm.md`, "A chart's values schema types the chart's own values"](../../../docs/guidance/engineering/helm.md#a-charts-values-schema-types-the-charts-own-values)).
  Correct the comment on the section in
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/config.py` where it no
  longer holds. Verify: both schema tests (unit), `make test-deployment-packaging` (static
  configuration), and no margin key left outside this change's directory, in the code
  or in the schemas' any-case patterns.
  Done: `make helm-values-schema` removed the margin's key from the three values schemas;
  both drift tests drop it and assert a stated one is refused. The comment on the section in
  bare metal's `config.py` still holds and is unchanged. Evidence: both schema tests (unit),
  each failing at 723dbc17; `make test-deployment-packaging` (static configuration, Helm
  4.3.0) passed, the scripts suite 1571 passed, 1 skipped. Outside this change's directory
  the key is left only in the tests that assert it is ignored or refused.
- [x] 6a.4 Verify the section, and with it everything since the tree the last validation
  record judged, the fixes made after it included (D15): 6a.1–6a.3's suites pass, the section
  checks pass as stated above, and the seller-stack evidence is recorded for this section's
  tree.
  End-to-end: every deal scenario starts storefronts with no connection, whose settings
  must read as before; the `storefront` smoke marker is in no lane. Both storefronts'
  `test_storefront_connection_status.py` (application integration) cover the schedule's
  refusal; none runs a `paid` marker, and none is owed (D15).
  Suites on the section's code (`make test`, local attempt `20261224T014738`, after the
  test matrix was widened): `core/storefront` 587 passed; VM storefront
  1176 unit (1 skipped) and 814 integration (3 skipped); bare metal 864. The 37 cases of
  `test_connection_config.py` passed after its parameters were widened by the fresh-context
  compliance check, which found no other breach of guidance. `change-workflow run
  pre-commit --base origin/dev`: `after-functional-change` and `pre-commit-functional`
  (`check-packaging`; `make test`) passed, and strict OpenSpec validation. It reports
  failed: its `make check-repository` fails at `citations` alone, the installed launcher
  run under `/bin/sh`. `make check-repository` run directly with the workflow's own Python
  as `CHANGE_WORKFLOW_PYTHON` passed all eight checks.
  Handoff: a setting's refusal that must hold in bare metal too goes in the model, since
  its loader never calls `storefront_connection_config`; section 10a's paid `connect` calls
  `require_renewable_payout_schedule` before any marker exists. A storefront's tests read
  `core-storefront` from the wheelhouse, so a change there needs `make dist` and the
  storefront's `make reinit` first.
  Seller-stack evidence, from the section's commit a7b7b149d (tree d133d5fd8): `make
  dist-release-set`, `make build-storefront
  IMAGE_SUFFIX=-connect-compute-storefront-cli`, giving
  `arkhai:storefront-connect-compute-storefront-cli`, image id
  `sha256:4c61824da5ccd16f1749925de6aaf64f1972ddbf06131fcd7fe4d9933d6690bb`, and `make
  test-seller-stack` against it (external-process integration): 3 passed, none skipped.
  End-to-end, confirmed: the pipeline's scenarios start storefronts with no connection,
  which read these settings as before; none runs a `paid` marker, and none is owed.

  Fixes from the triage of implementation review 137 (with validation 139 and the delegated
  reading 135), over c4369074f:
  - 137 F1: a failed `endpoint` check names `--storefront-url` or `base_url` and prints no
    URL; a `registry_write` result names its registry without the URL's user information,
    query or fragment, or not by URL where those cannot be told apart. The fresh-context
    check found the same echo in bare metal's refusal of a setting under
    `[registry.auth]` or `[registry.authorities]`, fixed with it. Accepted configurations
    are unchanged; a secret in a registry URL's path is still printed.
  - 137 F3 / O3: both paid-schedule startup tests fail if startup reaches the database
    boundary, and bare metal's also if it registers loops.
  - 137 F4 / O2: 6a.4's core storefront count, and the change index row.
  - 137 F5: the deferred row for the registry's administrator key methods names the
    storefront suite too.
  - 137 F2 / O1: validation 139 closed the gap; no edit.
  Evidence on the fixes' code (tree b134a62b0, local attempt `20261230T104606`, `make
  validate-local`: `check-packaging` and `make test` passed): `core/storefront` 593
  passed; VM storefront 1176 unit (1 skipped) and 817 integration (3 skipped); bare metal
  868. At c4369074f the new `check` cases fail in all three suites (`test-before`,
  `dist-arkhai-core-storefront`); the startup guards pass there, the code already refusing
  first. `after-functional-change` and `pre-commit` passed, strict OpenSpec validation and
  `make check-repository` among them. Two earlier attempts on the same tree failed at
  `test` for tools missing from the shell's `PATH` (`20261230T093321`, Cargo;
  `20261230T095631`, Helm); the same tree passed once they were on it. The seller-stack
  evidence for the fixes follows their commit.

  Seller-stack evidence for the fixes of review 137's triage, from their commit 262b4b378
  (tree fdca162c2): `make dist-release-set`, `make build-storefront
  IMAGE_SUFFIX=-connect-compute-storefront-cli-262b4b3`, image id
  `sha256:fc52d8ff47e7cd52780548a9380337f6dc60ed898ef0aedbca5517de7e670f59`, and `make
  test-seller-stack` against it (external-process integration): 3 passed, none skipped.

## 6b. The host clock proof's qualification

Delivers the record of whether an existing tool gives the clock proof D17 needs, read from
the storefront's own container on a local Kubernetes cluster
(D16, D17; `settlement-configuration`'s "A payout status is trusted only inside its window
under proven clock bounds", its clock proof and generation). It depends on nothing of the
provider's and nothing of section 7 onward. Its product is a section of `design.md`: it
changes no production code, chart, stack file or setting, and names no setting, mount or
reader, which are D17's to settle on these findings (design, "Open Questions").

- [x] 6b.1 Settle where the experiments run before any starts. They step a host's clock,
  stop its time daemon, and suspend and restart it, so they run only on a disposable machine
  or guest that nothing else uses, never on a shared host, on the VM the integrated Webapp
  validation uses, or on a cluster another change's validation runs in (D15). The machine
  runs a local cluster of its own.
  Where no such machine is available, stop, naming what is missing, and record nothing as
  observed. Evidence: the environment as 6b.4 records it.
- [x] 6b.2 List the existing tools that could meet D17's port and what each one's
  documentation states of each property, citing the documented source version, and choose
  those worth running. A documented property is cited, not proven again
  ([`testing.md`, "A dependency's documented guarantee is cited; a double of it is verified live"](../../../docs/guidance/engineering/testing.md#a-dependencys-documented-guarantee-is-cited-a-double-of-it-is-verified-live));
  what is undocumented, or depends on the container or the host, is run. A time daemon's or
  the kernel's error estimate alone does not qualify (D17). Evidence: the list, with why each
  tool left out was left out.
- [x] 6b.3 Run the chosen tools in turn, each at one named source version on the local
  Kubernetes cluster, until one qualifies or none is left, reading each from a container of
  the storefront's image beside a reading of the clock that container's process reads. Show:
  - its bound is about that system clock, and covers uncertainty and drift until the
    instant it holds until;
  - its source's identity and its generation can be read on both sides of a reading of the
    clock;
  - it states when it observed and until when it holds, on which clock, and when and how
    often it observes;
  - a clock step in each direction, a stopped daemon, a suspended host and a restarted host
    each read as no proof;
  - the generation changes, and never repeats, across each of those, across a disruption and
    recovery that no ordinary reader saw, and across a restart of the observer, and does not
    change across a routine refresh;
  - what independent evidence its time source is held to;
  - what the host must run and the container must mount, and with what privilege; and
  - what it does on a host lacking what it needs.

  Evidence: one observation per item, each made, failed or unproven naming what was
  missing, never inferred from another. An item failed or unproven leaves the tool
  unqualified.
- [x] 6b.4 Write the record into `design.md`, under D17, as "Qualification of the host's
  clock proof", so that another operator can rest on it without repeating it: the operating
  system, kernel, container runtime and cluster versions, the tool's source version and
  configuration, the storefront image's source commit and digest, each experiment's commands,
  and what each observed. It holds no host name, address, cluster name, account or raw log
  ([`repository-content.md`, "In a public repository"](../../../docs/guidance/engineering/repository-content.md#in-a-public-repository)).
  It says that the connection service may cite it and must still show for itself that its own
  conditions are equivalent. It ends with which tool, if any, qualified, and what the
  findings bear on: the tool, the setting that names the proof, the mounts and the
  generation's supply. Each of those is left to D17: a qualified tool goes to design
  to be named, and none qualifying returns the decision to design, with no substitute written
  here. Later work cites this record and runs no second study.
- [x] 6b.5 Verify the section: every item of 6b.3 has its observation,
  the disposable machine's cluster is taken down, no path outside the inert paths changed,
  and the section checks pass as stated above.
  End-to-end: none; nothing the pipeline deploys changes, and none is owed.

**Notes (6b).** No tool qualified: design, D17, "Qualification of the host's clock proof",
holds the record, and D17 returns to design for it. 9.1's item 5 is therefore unmet, and
sections 9–10c stay closed.

- 6b.1: one disposable KVM guest with its own local cluster, on a machine with no other
  guest; removed afterwards. A clock step, a suspend, a pause and a restart touched that
  guest alone.
- 6b.2, 6b.3: ClockBound 2.0.3 and 3.0.0 run; the rest left out on their documentation.
  Experiments at system level against the real tools on a local cluster; no repository
  suite exercises them, and the readers were written for the study and are not kept.
- 6b.4: the record. It states its results per item as made, failed or unproven; 3.0.0's
  forward step, unreachable sources and pause are unproven, since its client already read
  `FreeRunning` before each. A qualification that needs them settled would repeat those
  three; the tool fails on other items without them.
- A study of another tool settles each experiment's starting state first: a proof that has
  not returned to `Synchronized` after a step or a daemon restart makes the next
  observation worthless, and `kubectl exec -i` inside a piped script consumes the rest of
  it. A reader holding the segment mapped does not see a recreated file.
- The guest's own block on private network destinations was lost at its first restart and
  restored before the 3.0.0 time-source run.
- Section checks: `change-workflow run pre-commit ... --base origin/dev` passed, its
  citations check disabled there as the configuration says, and its last command, `make
  check-repository`, passing all eight checks. Strict OpenSpec validation passed.
- End-to-end: none; nothing the pipeline deploys changes. No `Owed by validation:` line.

## 7. The connection service's client kit

Replanned against the reviewed design. Delivers `kit/storefront-connection-client`
(distribution `arkhai-kit-storefront-connection-client`, import
`market_storefront_connection_client`): the vendored contract, the seller-services verifier,
and the connection service's client (D4, D7, D11; `seller-connection`, "The connection
service is found from a configured, signed document", "The provider's wire is held to its
published fixture"). Waits for the provider's reviewed publication.

- [ ] 7.1 Gate: identify the provider's reviewed publication — its version and the revision
  it was reviewed at. With none published, or one not reviewed, stop: nothing in sections
  7–8c starts on a draft, a private copy or an assumed message (D4). Vendor its schema and
  vectors under
  `kit/storefront-connection-client/src/market_storefront_connection_client/contract_data/`,
  with its publication record, as `kit/arkhai-payments` vendors Payments'. Compare it with
  the contract `design.md`'s Context states and with "What the provider's wire settles" in
  its Open Questions. A difference on a route, a field, a retry rule or the window, and an
  open question the wire does not itself answer, is a design question: record it in
  `design.md`, stop, and return to design before 7.2. The redemption window's anchor stays
  D8's, the instant the issuing request was written ahead, with no clock margin; a deadline
  the provider states can only shorten it. What the paid half needs of the publication is
  9.1's to judge, and its absence holds nothing here. Verify: a contract test holds each
  vendored file to its recorded digest.
- [ ] 7.2 Create the package, its `pyproject.toml` with an `allowed-dependencies` list as the
  other thin clients have, its entry in `manifests/release-components.json` in dependency
  order with its row in `docs/guidance/repository/published-packages.md`, its Make targets in
  `dist`, `test` and `init`, and its place in the locks (`make lock`). It is a thin client
  kit scoped to nothing. A path the installed workflow protects, or that this step's sandbox
  does not write, such as the Tests workflow's matrix that
  `scripts/tests/test_tests_workflow.py` holds to `make test`'s targets, is the
  orchestrator's to change, on the owner's word before the section starts, and the section
  commits it. Verify: `make check-architecture`, `make check-packaging`, and `make
  test-release-tooling`'s publish-matrix and workflow tests.
- [ ] 7.3 The seller-services verifier: accept the document only when its signature verifies
  under a configured directory principal, it is within its validity, and its environment is
  the configured one; take the `storefront-connection` entry's origin, verification URI and
  principals, and the `payments` entry when present; ignore unknown services; take nothing
  from a registry; and state each refusal's cause apart, since D6's kinds later depend on it:
  another environment, a well-formed signature by no configured principal, no signed document
  at all, past its validity, and not fetched. Verify with unit tests from the vendored
  vectors, one per cause, a valid document, and an unknown service ignored.
- [ ] 7.4 The client: each route signed through `kit/identity`'s version 3 request profile as
  `Market-Role: seller` with the service principal as audience, the `Storefront-Client-Proof`
  header on redeem and acknowledge, every answer verified under the version 3 response
  profile and refused past its `validUntil`, and each refusal typed, its times read from the
  process's one time source. Verify with contract tests replaying every vendored vector —
  signed requests, responses, client proofs and refusals — on an injected source set to the
  vector's instant; no test frames or signs a provider message itself (D4, D15).
- [ ] 7.5 Verify the section: 7.1–7.4's suites pass, and the section checks pass as stated
  above.
  End-to-end: none; no lane runs the connection service, and none is owed (D15).

## 8. `connect` for an `introductions` storefront

Replanned against the reviewed design. Delivers `connect` and `connect --resume` in both
CLIs over sections 4, 5 and 7: discovery, start, poll and redeem, install, and the
`installed` acknowledgement, refusing the case `paid` before anything starts (D1, D2, D7, D8,
D12, D13, D16; `seller-connection`, "A connection starts signed by the storefront's principal
with a fresh client key", "Issued credentials are installed into the existing secret overlay
only", "A manually owned value is never overwritten silently", "An interrupted connection
resumes from its state record", "Connecting never publishes"). Touches `core/storefront` and
both seller CLIs, and adds the connection service's double under `core/storefront/tests/`.

- [ ] 8.1 Build the connection service's double from the vendored vectors only (D4, D15),
  answering each route as the provider's table in `design.md` says, with controls for
  approval, denial, expiry, a lost reply, the window, and an unanswered request. Each control
  is a deterministic step, and the CLI's time source is injected at the vectors' instants.
  Verify: the double's answers are the vendored vectors' bytes (unit).
- [ ] 8.2 `connect`, for the case `introductions`: discovery (7.3), the refusals before the
  start (4.1, and 4.3 over `ConnectionValues` holding placeholders of the issued shapes,
  judged again with the real values), the start with a fresh client key, the user code and
  verification URI printed and nothing secret, polling, redeem, install (4.2), the credential
  checks (section 5), and the `installed` acknowledgement, every request and the overlay
  write recorded ahead (4.5). Payout readiness is no credential check (D2). Each composition
  supplies the resolver of section 4's handoff, raising `ConfigurationRefused` with messages
  that name settings and never values. The case `paid` is refused first, before discovery or
  any prompt, saying paid connections are not available in this storefront's build.
- [ ] 8.3 `connect --resume`, continuing by 4.5's rules, the case kept, and register
  `connect` in `domains/vms/storefront/src/market_storefront/cli.py` and
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/cli.py` as thin commands.
- [ ] 8.4 Verify 8.2–8.3 with application integration cases in both CLIs against the double,
  as D15 lists them: a first connection and one over an existing overlay; missing, expired
  and denied approval; a `started` operation resumed after more than ten minutes that keeps
  polling and reports the provider's expiry; an interrupted start; a lost redeem reply; an
  interrupted install; a lost acknowledgement; a resume past the window before `installed`; a
  lost `installed` reply resumed past the window; a duplicate acknowledgement; a rollback
  after the seller edited the overlay; a check failing before `installed`; an unreadable
  configuration, an unwritable overlay and an unresolvable `ca_bundle_path`, each refused
  before the start; a chart seller's rendered `storefront.json` as `--config`; a `paid`
  connect refused with nothing sent, written or prompted; an answer signed by another
  principal; and, after every case, no secret in the output, the state record or a log, and
  no listing written to any registry (D13).
- [ ] 8.5 Verify the section: 8.1–8.4's suites pass, and the section checks pass as stated
  above.
  End-to-end: none; no lane runs the connection service, and none is owed (D15).

## 8a. `connect verify`, replace and `disconnect`

Delivers the rest of the connection's lifecycle in both CLIs (D2, D8, D10, D12, D18's status
URL; `seller-connection`, "The acknowledgement is installed in the window and verified once
the storefront runs on the keys", "A registry write key is verified without a write", "A
replacement keeps the original credential until it is verified", "Disconnect ends only the
selected connection", and the status-reading rule of "A paid connection is judged on the
running storefront's report"). Touches `core/storefront`, `kit/arkhai-payments`,
`kit/arkhai-mediation` and both seller CLIs.

- [ ] 8a.1 One reading of the running storefront's status for every command that needs it, in
  `core_storefront/connection/`: at `--storefront-url`, else the configured `base_url`,
  through the administrator client signed as D2 says, accepting only an answer the configured
  `[Identity.principal]` signed for that request. With no administrator identity, or an
  unfilled `{ZEROTIER_IP}` template and no `--storefront-url`, it is refused before anything
  is sent and no program is started, naming what is missing. Verify with unit tests of each
  refusal and of which identity signs.
- [ ] 8a.2 `connect verify`: `verified` only when the status names this connection and every
  credential's check passes, never waiting on payout readiness; a definitive failure as D2's
  table defines it rolls back (4.4), restoring a replacement's predecessor first, then writes
  ahead and sends the disconnect (`disconnecting`), its report telling the seller to restart
  where the status named the connection; every other failure changes nothing and leaves
  `verifying`. Give the Payments and Mediation kits' access outcomes what D2's table reads,
  the authentication refusal (a 401, or the code the vendored contract gives a rejected
  credential), and classify it in `access_result`. A registry serving no check leaves its key
  `installed` and nothing `verified`.
- [ ] 8a.3 `connect --replace` (D10): `replaces` the current connection, installs over its
  values with the operation's backup, and rolls back on a check failing before `installed`.
  What becomes of a value the replaced connection owns and the replacement does not reissue
  follows the answer 7.1 brought back from "What the provider's wire settles"; with no answer
  recorded in `design.md`, this task does not start.
- [ ] 8a.4 `disconnect --connection <id>` (D10): refused without `--connection` or with an id
  the marker does not name; a preview without `--apply`; with `--apply` the signed disconnect
  first, then removal of only the values whose `owns` digest still matches, naming any the
  seller changed; nothing local changes when the service is unreachable. Register `connect
  verify` and `disconnect` in both CLIs.
- [ ] 8a.5 Verify 8a.1–8a.4 with application integration cases in both CLIs against 8.1's
  double and each storefront's served status, as D15 lists them: a storefront not restarted,
  then restarted; a lost `verified` reply; a resume in `verifying` past the window; a
  definitive failure after `installed`, for a first connection and a replacement, rolled back
  then disconnected, telling the seller to restart; an unknown check result, a Payments 500
  and a wrong-account 403 each changing nothing; a disconnect resumed after no answer; a
  failed replacement; `verify` with no administrator identity refused, an unlisted storefront
  principal answered 403, another principal at the URL refused, and a templated `base_url`
  with and without `--storefront-url`, nothing sent and the phase unchanged without it; a
  bare `disconnect` and a mismatched `--connection` changing nothing; `disconnect
  --connection <id> --apply` with every value unchanged and with one the seller changed; and
  no listing written to any registry (D13).
- [ ] 8a.6 Verify the section: 8a.5's suites and the changed kits' suites pass, and the
  section checks pass as stated above.
  End-to-end: none; no lane runs the connection service, and none is owed (D15).

## 8b. `check --report`

Delivers the report of `check`'s result as the storefront's claim, its one write (D9;
`seller-connection`, "Readiness is checked without writing and reported as the storefront's
claim"). Takes 11.1's report; its payout check is section 10a's. Touches `core/storefront`
and both seller CLIs.

- [ ] 8b.1 With `--report`, for a connected storefront, send the result as
  `arkhai.storefront-connection-checks.v1` through 7.4's client; `report` is `sent`, `failed`
  with its code, or `not_run` with no connection; run bare it is `not_requested` with the
  report it would send; exit 1 on a failed report, printing every check. Until section 10a
  supplies it, `payout` stays `not_run` `not_supplied` for a `paid` marker, never `ok`.
  Verify with application integration cases in both CLIs against 8.1's double: an
  `introductions` storefront's report sent with `payments`, `mediation` and `payout`
  `not_run`; a storefront with no connection; a bare `check` sending nothing; a report
  refused, and one unanswered, with every check printed.
- [ ] 8b.2 Verify the section: 8b.1's suites pass and the section checks pass as stated
  above.
  End-to-end: none, and none is owed (D15).

## 8c. The seller's connection procedures

Delivers the seller's procedures for an `introductions` connection (D1, D9, D10, D14), once
the behaviour is proven. Takes 12.1's procedures; the paid seller's are section 10c's.

- [ ] 8c.1 `docs/seller-quickstart.md`, "2. Configure" and "5. Bring it up", and
  `docs/bare-metal-seller-quickstart.md`, "Prepare service credentials", with a section
  "Connecting the storefront" in each: the `[StorefrontConnection]` section; the named
  administrator and reachable URL `connect verify` needs; where the CLI runs in each
  deployment — for the chart, the only operator deployment, the export of the Secrets' files, the
  release's rendered `storefront.json` as `--config`, the one-off `docker run` of the
  release's image, and loading the written overlay back into its Secret; `connect`, the
  restart, `connect verify`, `check --report` as the seller's reporting step, and replace and
  `disconnect --connection <id> --apply`; and `check-mediation --origin` as the step that
  verifies a rule system, which `check` does not (review 151, F4). They say that the CLI connects `introductions` and
  offer no paid connection. Verify every command they give against 8.4's, 8a.5's and 8b.1's
  cases, and `make check-doc-citations CHANGE=connect-compute-storefront-cli`.
- [ ] 8c.2 State in both storefronts' `check` help that its Mediation check reads each
  credential's case list and verifies no rule system, naming `check-mediation --origin` for
  that (review 151, F4).
- [ ] 8c.3 Prove the mounted connection on a chart release on a local cluster, as part of
  Helm validation (D15; review 151, F1): with the installed marker in the overlay of the
  storefront's Secret, the storefront's administrator status, read through the typed client,
  names the connection; the documented one-off `docker run` of the release's image rewrites
  the exported overlay through the library's write functions; and, loaded back into the
  Secret and restarted, the storefront names the replacement. The status assertion is shown
  to fail where the mounted overlay lacks the marker.
- [ ] 8c.4 Verify the section: 8c.3's proof passes in Helm validation, and the section
  checks pass as stated above.
  End-to-end: 8c.3's proof, in Helm validation; no pipeline lane runs it.

## 9. The payout status, trusted only under proven clocks

Replanned against the reviewed design; it replaces the clock-margin rule this section held.
Delivers, in the client kit, the clock proof port, D17's rule as one function, and the
payout probe, wired to nothing yet (D6, D11, D17;
`settlement-configuration`, "A payout status is trusted only inside its window under proven
clock bounds", and the probe's step and result rules in "A connected paid storefront holds
Arkhai payments on payout readiness"). Touches `kit/storefront-connection-client` only.

- [ ] 9.1 Gate for sections 9–10c. Before any of their code, confirm each of these is
  published and reviewed, and record in `design.md`, D17, which publication gives it:
  1. vectors showing the payout answer's `read_at`, `valid_until` and states, and which
     states are authenticated negatives;
  2. the payments service's operating bound for each environment, over the two signed
     instants, with evidence that incompatible versions fail closed before any widening;
  3. the ordering contract for a ready and a negative status, with the instants it signs;
  4. the connection service's account of its own verification and clock proof;
  5. section 6b's record, naming a tool qualified on Kubernetes; and
  6. the seller-services document's signed `payments` entry (D5).

  Confirm too that D17 names the qualified tool, the setting that says where the proof is,
  what the charts mount, and what supplies the generation, reviewed,
  and that this list has been amended with the tasks that build that reader, setting and
  mounts and prove them on a chart release and by the charts' render tests. Any item missing:
  stop with nothing written in these sections, naming it. None is assumed, stood in for by a
  double, or taken from a draft, and no item is waived by the others. An item its publisher
  cannot give returns D17 to design; the reader's tasks return this list to planning.
- [ ] 9.2 Vendor what 9.1 confirmed beside 7.1's contract, the operating bound keyed by
  environment and held to its digest, and read a payout answer strictly: a status with no
  `read_at`, one living more than 60 seconds past it, or an undefined state is outside the
  contract, whole. Verify with contract tests over the vendored vectors.
- [ ] 9.3 The clock proof port, structural, giving evidence and no time: the bound on the
  system clock's distance from UTC, when it was observed and until when it holds, whether the
  clock was disrupted, the generation, the source's identity and the time source it applies
  to (D11); and D17's rule, one pure function over a status, the proof read before and its
  identity and generation read again after one reading `t` of the process's source, and the
  operating bound, returning trusted, not yet open, expired, contradicted, or which evidence
  is missing, stale, disrupted, changed or inapplicable. Verify with unit tests over a proof
  double and an injected source, D15's list in full: the reading taken once; a proof observed
  within the reading's second accepted and at the next refused; one ending within that
  second; identity or generation changing around the reading; a proof for another time source,
  and an unqualified one; each bound just inside, at and just past `read_at` and
  `valid_until`, equality at the end expired; the whole-second interval rounded against
  trust; each uncertainty moving both ends; a proof absent, stale or disrupted; a generation
  changed between two reads with nothing read between, and a routine refresh keeping it; and
  a contradiction told apart from a window not yet open.
- [ ] 9.4 The probe: a step records the proof's identity and generation, resolves the service
  through 7.3, keeping a verified document until its validity ends judged at D17's latest
  instant, requests payout status under a new request id, verifies the answer, and keeps it
  with the time it was taken, one monotonic budget bounding the whole step. A failed step ends
  trust at once; an authenticated negative dominates until a fresh step reads a ready status
  later by more than twice the bound on the ordering contract's instants, a failed step
  between not clearing it; a newer ready status not yet in its window leaves a coherent held
  one its own window alone; nothing survives a restart. Each cause of D6's table is its own
  typed reason. Verify with unit tests on an injected source and a proof double: every cause;
  a document fetch spending the whole budget; a slow answer in and past its window; a ready
  status within twice the bound of a negative and beyond it; coherent and incoherent newer
  statuses; an unsigned gateway error; and no request sent but the step's.
- [ ] 9.5 Verify the section: 9.2–9.4's suites pass, `make check-architecture` passes, and the
  section checks pass as stated above.
  End-to-end: none; nothing composes the probe yet, and none is owed.

## 9a. The publication hold

Delivers the `authority` blocker kind, publication ruling a mechanism out on it, and both
storefronts holding paid publication on the probe's last result (D6, D7, D13, D14;
`settlement-configuration`, "A connected paid storefront holds Arkhai payments on payout
readiness" and the modified "Readiness blockers state their kind"; `storefront-publication`,
the modified "A compute candidate with no settlement option yields no listing"). Touches
`kit/settlement-runtime`, `kit/capacity-publication` where it reads kinds,
`kit/arkhai-payments`, and both compute storefronts' compositions.

- [ ] 9a.1 Add `authority` to `ReadinessBlockerKind`
  (`kit/settlement-runtime/src/market_settlement_runtime/configuration.py`), reported by
  status; a mechanism reporting one is ruled out as on a `configuration` blocker, and only
  one whose every blocker is `reachability` is unknown. Check every reader of a kind,
  `domains/apicredits/storefront`'s listing service among them. Verify with unit tests: an
  `authority` blocker rules its mechanism out, alone and beside a `reachability` one, and a
  `reachability` one alone still holds.
- [ ] 9a.2 Arkhai payments' readiness
  (`kit/arkhai-payments/src/market_arkhai_payments/settlement_config.py`) reads the probe's
  last result through the readiness resources, structurally, so the kit depends on no client
  kit; judges it by 9.3's function at that moment; calls nothing; and states
  `payout_not_ready` with its kind by cause, its own reason, the action that clears it, none
  loosening a time check, and when the last step ran, allowlisted as public detail. No marker,
  or `introductions`, reads neither status nor proof. Verify with unit tests of each row of
  D6's table.
- [ ] 9a.3 Register `payout-status-probe` in both compositions
  (`market_storefront/lifecycle_steps.py`, `arkhai_bare_metal_storefront/lifecycle_steps.py`)
  only for a `paid` marker, on the kit loop controller with its pause and explicit step, one
  step per interval between starts and the first at startup, and hand its result to readiness
  (`settlement_composition.py` in each).
- [ ] 9a.4 Verify 9a.2–9a.3 with application integration cases in both storefronts, with an
  injected source, a proof double through the port and explicit steps, as D15 lists them: a
  `paid`, an `introductions` and no marker, and an unresolvable document; an authenticated
  negative to ready; ready to expired, the loops held or not; ready to a missed answer, a
  generic error and an answer that does not verify, each ending trust at once; a clock step
  and a stale proof ending it between two steps; a proof lost and restored between two reads
  and across a restart, restoring alone granting nothing; the document unreachable while the
  status route answers, and the reverse; the preflight sending nothing; a missing proof and a
  missing bound each leaving the storefront started, its introductions publishing and an
  accepted deal serviced; a host's proof under injected time refusing no startup; and a
  published paid-only listing closed on an authenticated negative and reopened under its
  identity once a ready status is trusted, held through an outage and an unsigned gateway
  answer, with contact options publishing throughout.
- [ ] 9a.5 Verify the section: 9a.1–9a.4's suites pass, `make check-architecture` passes, and
  the section checks pass as stated above.
  End-to-end: `e2e_vm_payment_purchase`, `e2e_vm_recurring_purchase`,
  `e2e_bare_metal_payment_deal` and `e2e_credits_payment_deal` exercise Arkhai payments
  readiness for storefronts with no connection, which must be unchanged; none exercises the
  hold, and none is owed (D15).

## 10. The acceptance gate

Replanned against the reviewed design. Delivers the refusal of an Arkhai payments acceptance
without a payout status trusted at that moment, as a typed retryable refusal answered 503
`payout_not_ready` (D6, D11; `settlement-configuration`, "A connected paid storefront accepts
no Arkhai payments deal without current payout readiness"). Touches
`kit/negotiation-runtime`, `kit/storefront`, both compute storefronts, and
`core/storefront-client`.

- [ ] 10.1 Add the retryable refusal beside `NegotiationUnavailableError` in
  `kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`; answer it 503 with
  `error` `payout_not_ready`, the deal's mechanism and the hint, the negotiation left open, in
  the VM `controllers/negotiate_controller.py`, the bare-metal `api.py`, and the administrator
  routes both serve from `kit/storefront/src/market_storefront_kit/deal_control_routes.py`,
  since an administrator's acceptance passes the same gate; classify it in
  `core/storefront-client` as retryable by a new acceptance request with a new request id.
- [ ] 10.2 Each composition's acceptance hook reads the probe's last result synchronously and
  judges it by 9.3's function at that moment, raising the refusal for an Arkhai payments deal
  without a trusted ready status, every cause alike and nothing of its cause in the answer.
  Every other mechanism, every deal already accepted, and every storefront without a `paid`
  marker are unchanged.
- [ ] 10.3 Verify with application integration cases in both storefronts through the typed
  client: a held listing's paid acceptance refused during an outage; an authenticated
  negative, an expired status and a missing proof answered exactly alike; on every acceptance
  path, the opening's, the buyer's and the administrator's; after a step reads a fresh trusted
  status, an exact retry answered the same recorded 503 while a new request is accepted; a
  deal accepted before the status was lost serviced to its end; a storefront with no
  connection unchanged; and the client's classification.
- [ ] 10.4 Verify the section: 10.1–10.3's suites pass, and the section checks pass as stated
  above.
  End-to-end: `e2e_vm_payment_purchase`, `e2e_buy` and `e2e_bare_metal_payment_deal`
  exercise acceptance at storefronts with no connection, unchanged; none
  exercises the refusal, and none is owed (D15).

## 10a. The storefront's report, paid `connect` and the payout check

Delivers the administrator status report, the CLI's reading of it, and paid `connect`, which
nothing before this section admits (D2, D5, D6, D7, D9, D18; `seller-connection`, "The
Payments and Mediation credential is installed only against signed origins", "A paid
connection is judged on the running storefront's report", and the payout check of "Readiness
is checked without writing and reported as the storefront's claim"). It follows sections 9a
and 10 because the report states that the build enforces both. Touches both storefronts'
status, `core/storefront-client`, `core/storefront` and both seller CLIs.

- [ ] 10a.1 A storefront with a proof source configured reports in its signed status, to the
  administrator role alone and with or without a connection, D18's fields: the proof's state
  judged at the read, its configured environment, service document and Payments origin, and
  its operating bound for that environment; and for a `paid` connection its payout judgement
  and cause, the connection id and the status's payee. It adds no record, network call or
  write. The client reads it typed, with its fixture beside
  `storefront_client/fixtures/system_status.py`. Verify with application integration cases in
  both storefronts: each proof state; no marker, `introductions` and `paid`; no proof source
  and so no report; absent for a `service` reader and on `/health`; and no key, credential or
  digest in it.
- [ ] 10a.2 Paid `connect`: before anything starts, refuse, naming what is missing, a document
  without the signed `payments` entry, a configured Payments or Mediation origin other than
  the signed one, a schedule 6a.2's function refuses, no operating bound in the CLI's own
  contract, and a report, read through 8a.1, whose proof is not current, whose inputs differ
  from `--config`'s, or whose bound is absent or another value; no report, no administrator
  identity, no answer and another principal each refuse it too. Then install the Payments and
  Mediation credential with the registry keys, and replace 8.2's refusal of the case. A first
  paid connection needs no key a connection issues.
- [ ] 10a.3 `check`'s `payout` in both CLIs, from the same reading: `ok` only as D18 states,
  otherwise `failed` with its own code, `input_not_given` with no usable URL included, and
  never `not_run` for a `paid` connection; it sends no payout request and reads no proof of
  its own.
- [ ] 10a.4 Verify 10a.2–10a.3 with application integration cases in both CLIs, the CLI and
  the storefront on different hosts, against 8.1's double extended from the vendored vectors,
  as D15 lists them: a first paid connection from no marker and from `introductions`, each
  with only the proof setting and the service origins configured; a proof on the CLI's host
  only, and on the storefront's only; no bound, and another value than the CLI's; a missing
  `payments` entry; an origin that differs; a schedule that can renew nothing; a templated
  `base_url` with and without `--storefront-url`, nothing sent or started without it; no
  administrator identity; no report; another principal at the URL; another or a previous
  connection loaded; an input, an installed value or a payee differing from the files named; a
  `check` whose proof is missing and a `check --report` carrying it; `connect verify`
  acknowledging `verified` while payouts are held; a paid replacement, its definitive failure
  and `disconnect --apply`; and an `introductions` connect going ahead in every one of those
  refusals.
- [ ] 10a.5 Verify the section: 10a.1–10a.4's suites pass, and the section checks pass as
  stated above.
  End-to-end: none; the `storefront` smoke marker is in no lane. 10a's application
  integration cases are to read the status of a storefront with no proof source, which must
  carry no report; none runs a paid connection, and none is owed (D15).

## 10b. The rollback gate's proof

Delivers the proof, in each domain, that a storefront with an installed `paid` connection can
be rolled back to the published release without selling unheld, or the finding that it
cannot (D14, D15 "The rollback gate", Migration Plan). Touches `e2e-tests/` alone: a system
test per domain, since it needs a storefront, its registry, its site and the payments double
together, in no lane.

- [ ] 10b.1 A module for each domain under `e2e-tests/tests/e2e/roles/scenarios/vms/` and
  `.../bare_metal/`, with a target of its own in `e2e-tests/Makefile` that takes the two
  storefront images by digest, defaults neither, and fails on a missing image or a skip. The
  newer side is an image built from the commit under test; the older is the published release
  rolled back to, `marketplace-v0.5.0` or a later one if published by then, run from its
  published artifacts and held to the digests its bill of materials records, never a rebuild
  of its tag. It builds, pushes and cuts no release, and uses the lanes' doubles and
  development values alone. No test signs a provider message (D4), so the record says how the
  deal accepted before the rollback was accepted.
- [ ] 10b.2 Run it over the Migration Plan's steps on both sides and in both domains, one
  observation for each item D15 lists: the effective `enabled` under every configuration layer
  and deployment override; startup with another mechanism, and the refusal with none; paid
  terms withdrawn in the store and at every registry, from every clause tier, with Arkhai
  payments alone and among others; an unreadable clause or input failing the withdrawal check
  and so blocking; an operator approval mode, where a release has one, keeping no paid terms;
  a fresh and an in-flight acceptance both refused; and the deal accepted before serviced to
  its end by the older release. Evidence: the commit, both images' digests, the release's tag,
  and each observation made, failed or unproven. One failed or unproven in a domain blocks
  the rollback there and returns the question to design; nothing is worked around, and no
  publication rule changes.
- [ ] 10b.3 The proof that counts is over the commit a validation passed. Where that commit
  differs from the one 10b.2 ran on in any path outside the inert paths, by a triage's fix or
  a merge, 10b.2 is run again on an image of it, and its digest recorded, before any document
  offers the rollback.
- [ ] 10b.4 Verify the section: 10b.2's record is complete for both domains, `make
  test-e2e-unit` passes and holds the modules out of every lane, and the section checks pass
  as stated above.
  End-to-end: the two modules this section adds, in no lane, since the pipeline has no
  published release's images; the lanes' payment scenarios stand unchanged. None is owed.

## 10c. The paid seller's documents

Delivers the paid seller's procedures and what a paid connection needs of its host (D5, D6,
D9, D17, D18), once the behaviour is proven. Takes 12.1's paid part.

- [ ] 10c.1 `docs/seller-quickstart.md` and `docs/bare-metal-seller-quickstart.md`,
  "Connecting the storefront": what a `paid` connect needs before it starts — a running
  storefront with its clock proof source configured and mounted as D17 settled it, an
  administrator named, its URL reachable from the CLI, and the Payments and Mediation origins
  the signed document names; that a proof is needed for a paid connection and for nothing
  else; what `payout_not_ready` tells an operator, cause by cause, with no action that
  loosens a time check; and that a seller without a proof sells by introduction, or through a
  manual paid configuration, as before. `docs/operator-handbook.md`, "Payments access", gains
  "The host's clock proof": running the qualified tool, and reading its state in the status.
  Neither offers the rollback, which 13.9 writes only on 10b's proof. Verify every command
  against 10a.4's cases, and `make check-doc-citations CHANGE=connect-compute-storefront-cli`.
- [ ] 10c.2 Verify the section: the section checks pass as stated above.
  End-to-end: none.

## 11. `check --report` (moved)

Its tasks moved so that each stands where its dependencies are met: the report with the
`introductions` half, the payout check with the paid half.

- [x] 11.1 (Moved to section 8b.) The `--report` write is 8b.1's; the payout check, which
  reads the running storefront's report rather than running a probe (D18), is 10a.3's.
- [x] 11.2 (Moved to section 8b.) The section's verification is 8b.2's and 10a.5's.

## 12. The seller documents (moved)

Its tasks moved with the behaviour each documents.

- [x] 12.1 (Moved to section 8c.) The connection procedures are 8c.1's; the paid seller's are
  10c.1's.
- [x] 12.2 (Moved to section 8c.) The section's verification is 8c.4's and 10c.2's.

## 13. Closeout

- [ ] 13.1 Comment hygiene: run `change-workflow check change-names` and `change-workflow
  check task-references` for the change, and `make check-comment-hygiene`; a comment that
  narrates the change, or names a task, section or decision, returns the change to
  implementation.
- [ ] 13.2 Import placement: confirm every import the change added is at module level, or has
  its reason beside it; one that should move returns the change to implementation.
- [ ] 13.3 Documentation compliance: re-check D1–D18 against `openspec/README.md`'s
  "Documentation placement" and each destination below, and that each permanent document
  written describes the current state.
- [ ] 13.4 Narrative compression: shorten the completed tasks' notes to final behaviour,
  keeping section 6b's record whole in `design.md`.
- [ ] 13.5 Roadmap currency: no goal or gap row of `docs/development/ROADMAP.md` names this
  change; confirm none should, or record what it closes.
- [ ] 13.6 Campaign index currency: update this change's row in
  `openspec/changes/README.md` (no campaign) to the closeout's state, keep the unowned rows it
  found (the VM `check`'s database reading, the loaders' list merging), and run `make check-change-index`.
- [ ] 13.7 Packaging (`openspec/README.md`, "Packaging"): run `make check-packaging` and
  resolve every failure, then `make check-architecture-change
  CHANGE=connect-compute-storefront-cli`, which must find no exception row this change
  owns.
- [ ] 13.8 End-to-end pipeline (`openspec/README.md`, "End-to-end pipeline"): record the
  pipeline run the latest passing validation gathered, its result, and the scenarios named
  on the sections' `End-to-end:` lines. Beside it, record the chart proof and the
  rollback gate's, confirming each was made on a tree differing from the validated commit in
  inert paths alone; one that was not returns the change to implementation.
- [ ] 13.9 Promotion: write the design-promotion record and promote each decision to its
  destination, then run `make check-spec-index CHANGE=connect-compute-storefront-cli`:
  - D1, D2, D5, D8, D9, D10, D12, D13, D18: `openspec/specs/seller-connection/spec.md`,
    written by the archive from the delta.
  - D1, D2, D4, D8, D11, D17's clock proof port, D18: the capability's new companion, an
    `architecture.md` beside that `spec.md` — sections on the overlay installation and its
    rollback, the two-phase acknowledgement, the vendored fixture, the state record, the
    placement, the clock proof port, and the running storefront's report;
    `openspec/specs/README.md` gains the capability's row, naming its spec and companion.
  - D7: a new `configuration.md` beside that `spec.md`, the `[StorefrontConnection]` section
    with every key and default, the schedule's refusal, and the setting D17 names for the
    proof.
  - D3: `openspec/specs/registry-discovery/spec.md` (the archive) and its
    `architecture.md`, "Write admission", with the key refusals' body codes.
  - D6: `openspec/specs/settlement-configuration/spec.md` (the archive), its
    `configuration.md` ("An Alkahest section that cannot settle makes Alkahest unready", for
    the third kind, and a new section on payout readiness, its causes and
    `payout_not_ready`), and its `architecture.md`, "Readiness, publication, and selection"
    (the `authority` kind and the probe beside the chain probe);
    `openspec/specs/storefront-publication/spec.md` (the archive), its `architecture.md`,
    "Reconciliation" and "Holding or closing a listing the storefront cannot fully derive",
    and its `configuration.md`, "Storefront listing shapes and pool overrides", where a
    blocker's kind is read; and
    `docs/guidance/repository/deterministic-tests.md`, "Pause the loop, then advance it
    explicitly", the `payout-status-probe` loop in both compute storefronts' rows.
  - D17: `openspec/specs/settlement-configuration/spec.md` (the archive), its
    `configuration.md` (what each clock cause means to an operator), and its
    `architecture.md`, "Readiness, publication, and selection": the rule, what each party is
    relied on for, what the bounds leave, and what section 6b's record showed of the qualified
    tool, stated as facts of the system. The host's requirement is already in the operator
    handbook and the quickstarts (10c.1).
  - D11: `docs/development/ARCHITECTURE.md`, "Kit areas", the client kit among the thin
    client kits, and its diagram, `docs/development/diagrams/kit-areas.drawio` with its
    export.
  - D14: the rollback gate and its sequence, `docs/operator-handbook.md`, "Upgrading a
    deployment", as "Rolling back over a paid connection", linked from both quickstarts,
    only for a domain whose 10b.3 proof passed on the validated commit; for any other, the
    handbook says that such a rollback is not supported. Compatibility against the last
    release has no permanent destination.
  - D15: `docs/development/TESTING.md`, "Private Service Dependencies", the connection
    service's double, and the rollback modules beside the scenarios in no lane.
  - D9, D10 and D1's procedures are already in the seller quickstarts (8c.1).
  - D16: no permanent destination.
- [ ] 13.10 Guidance placement: read the guidance the change wrote — the two capability
  `configuration.md` files, `published-packages.md`'s row and `deterministic-tests.md`'s —
  against the layer test, and run `make check-guidance`.
- [ ] 13.11 Documentation citations: run `make check-doc-citations
  CHANGE=connect-compute-storefront-cli` and resolve every citation it reports, then
  `change-workflow openspec validate connect-compute-storefront-cli --strict`.
- [ ] 13.12 Archival: `change-workflow openspec archive connect-compute-storefront-cli -y`,
  merging the `seller-connection`, `registry-discovery`, `settlement-configuration` and
  `storefront-publication` deltas, confirm strict validation passes, and read each merged
  `spec.md` against the code shipped, fixing there any text behind it.
