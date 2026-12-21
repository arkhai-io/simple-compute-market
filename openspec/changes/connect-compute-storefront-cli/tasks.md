# Tasks

Sections 1–6 depend on nothing of the provider's. Sections 7–12 implement the provider's
wire and start only once the marketplace connection service has published its reviewed
schema and test vectors, vendored in 7.1 (design D4, D16). No section performs a live
provider, account, registry or credential operation, and no section runs the full VM lane
while the integrated Webapp validation uses the VM (D15).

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
  End-to-end: none exercises the check; `registry` and `multi_registry` exercise the
  registry's unchanged write admission. None is owed: the CLI's use of the check is proven
  at application integration in section 8 (D15).
  Done: `change-workflow run pre-commit connect-compute-storefront-cli --base origin/dev`
  (the change lands on `dev`): the relock, the packaging check and the workflow's default
  checks passed, and two failures were this session's environment rather than the change.
  `make test` stopped at `test-deployment-packaging`, whose `make -C helm test-render` found
  no `helm` binary, after every suite before it passed (`scripts/tests` 1540 passed); the
  targets after it, run alone with `make -k`, all passed. `make check-repository` failed
  only `check-citations`, whose `CHANGE_WORKFLOW_PYTHON` reads the installed
  `change-workflow` launcher's `/bin/sh` shebang; the same script run with the workflow's
  own Python reports every citation resolving.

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
  End-to-end: `storefront` reads the status of storefronts with no connection, unchanged;
  none exercises a marker, and none is owed (D15).
  Done: `change-workflow run pre-commit connect-compute-storefront-cli --base origin/dev`:
  the relock, the packaging check and the workflow's default checks passed, and the two
  failures were the same environmental ones as 1.3's. `make test` stopped at
  `test-deployment-packaging` for want of a `helm` binary, every suite before it passing,
  and the targets after it, run alone with `make -k`, all passed; `check-citations` ran
  under `/bin/sh`, and run with the workflow's Python reports every citation resolving.
  The charts' render tests, which read the regenerated values schemas through `helm
  template`, are the suite this session could not run; the values-schema cases in each
  storefront's suite pass, and the committed schemas match the generator.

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

## 5. `check`, read-only when run bare

Delivers `check` in both seller CLIs through a checks port, read-only when run bare, with
the check vocabulary and `not_run` for a check not supplied (D9, D11; `seller-connection`,
"Readiness is checked without writing and reported as the storefront's claim", its bare
cases; "A registry write key is verified without a write"). The `--report` write is
section 11's. Touches `core/storefront`, `core/registry-client`, and both seller CLIs.

- [ ] 5.1 The checks port in `core_storefront/connection/checks.py`: each check name
  (`payments`, `mediation`, `settlement`, `registry_write`, `endpoint`, `payout`) maps to an
  operation returning its name, `ok`, `failed` or `not_run`, its code and action, and no
  secret; a check not supplied, or not applicable, is `not_run`. The JSON document carries
  every check and a `report` entry, `not_requested` when run bare; exit 1 on any failed
  check. Verify with unit tests of the document, the vocabulary and `not_run`.
- [ ] 5.2 The `registry_write` check: a typed call of section 1's route in
  `core/registry-client`, its 401 and 403 told apart from an unknown route (reported
  `installed`, naming the registry) and from any other failure (D2's table, D3). Verify
  with library integration cases against the composed registry in both write-key modes.
  Amended by section 1: the typed call itself, `check_write_access` on both registry
  clients, landed with the route in 1.2; this task is the check over it and the
  classification of its answers.
- [ ] 5.3 Register `check` in `market-storefront`
  (`domains/vms/storefront/src/market_storefront/cli.py`) and `bare-metal-storefront`
  (`arkhai_bare_metal_storefront/cli.py`), each composition supplying the adapters over
  the calls its CLI already makes — the Payments and Mediation access checks, the
  settlement preflight, the endpoint's reachability — and payout status as `not_run` until
  section 9. Verify with application integration cases in both CLIs: an `introductions`
  storefront's `payments`, `mediation` and `payout` `not_run`; a refused Payments check
  exiting 1 with no credential printed; a composition supplying no Mediation check
  reporting it `not_run`; and nothing written anywhere.
- [ ] 5.4 Verify the section: 5.1–5.3's suites pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none; the existing `check-payments` and `check-mediation` commands are
  unchanged.

## 6. The VM Compose stack's secret overlay

Delivers the secret overlay's read-only mount for the VM Compose seller's storefront, from
a gitignored copy of a committed `.example` (D1, D14). Touches `compose/seller.yml`, the
stack's configuration directory and `.gitignore`.

- [ ] 6.1 Commit `storefront.secrets.toml.example` beside the stack's configuration,
  naming every field the overlay may hold, with no value; gitignore its copy; mount the
  copy read-only at `/etc/arkhai/storefront.secrets.toml` in `compose/seller.yml` through a
  long-form bind with `create_host_path: false`, its source a variable that must be set
  (`${SELLER_SECRETS_FILE:?…}`, as `SELLER_IDENTITY_CREDENTIAL_FILE` is), so a missing
  variable or file refuses the stack's start naming it and never mounts an empty
  directory. Verify with a static configuration test rendering `docker compose config`:
  the mount is read-only, a missing variable is refused naming it, and the `.example`
  holds no value.
- [ ] 6.2 Verify the stack's storefront reads the mounted overlay: an integration case
  starting the stack's storefront service alone, with a synthetic overlay holding an
  installed marker and the stack's other services absent or doubled, reads its status
  through the administrator client and finds the connection id. It starts no VM.
- [ ] 6.3 Verify the section: 6.1–6.2's tests pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none; the pipeline's lanes do not run `compose/seller.yml`.

## 7. The connection service's client kit

Delivers `kit/storefront-connection-client` (distribution
`arkhai-kit-storefront-connection-client`, import `market_storefront_connection_client`):
the vendored contract, the seller-services verifier, and the connection service's client
(D4, D7, D11; `seller-connection`, "The connection service is found from a configured,
signed document", "The provider's wire is held to its published fixture"). Waits for the
provider's reviewed publication.

- [ ] 7.1 Identify the provider's reviewed publication — its version and the revision it
  was reviewed at — and vendor its schema and vectors under
  `kit/storefront-connection-client/src/market_storefront_connection_client/contract_data/`,
  with its publication record, as `kit/arkhai-payments` vendors Payments'. Where it differs
  from the contract `design.md`'s Context states on a route, a field, a retry rule or the
  window, stop: it is a design question. Verify a contract test holds the vendored files to
  their recorded digests.
- [ ] 7.2 Create the package, its `pyproject.toml`, its entry in
  `docs/development/ARCHITECTURE.toml` as a thin client kit scoped to nothing, and its
  place in the workspace and locks (`make lock`). Verify `make check-architecture` and
  `make check-packaging` pass.
- [ ] 7.3 The seller-services verifier: accept the document only when its signature
  verifies under a configured directory principal, it is within its validity, and its
  environment is the configured one; take the `storefront-connection` entry's origin,
  verification URI and principals and the `payments` entry when present; ignore unknown
  services. Verify with unit tests from the vendored vectors: a valid document, another
  environment, another signer, an expired document, an unknown service ignored.
- [ ] 7.4 The client: each route signed through `kit/identity`'s version 3 request profile
  as `Market-Role: seller` with the service principal as audience, the
  `Storefront-Client-Proof` header on redeem and acknowledge, every answer verified under
  the version 3 response profile and refused past its `validUntil`, each refusal typed.
  Verify with contract tests replaying every vendored vector — signed requests, responses,
  client proofs and refusals — and no test framing or signing a provider message itself.
- [ ] 7.5 Verify the section: 7.1–7.4's suites pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none; no lane runs the connection service, and none is owed (D15).

## 8. `connect`, `verify`, replace and `disconnect`

Delivers the connection lifecycle in both CLIs over sections 4 and 7: start, poll and
redeem, install, the `installed` acknowledgement, `verify` with its administrator-signed
status read and the definitive-failure table, replace, and `disconnect` with its named
target and preview (D2, D5, D8, D10, D12, D13; `seller-connection`, every requirement but
the `--report` write). Touches `core/storefront` and both seller CLIs, and adds the
connection service's double under `core/storefront/tests/`.

- [ ] 8.1 Build the connection service's double from the vendored vectors only (D4, D15),
  answering each route as the provider's table in `design.md` says, with controls for
  approval, denial, expiry, a lost reply, the window, and an unanswered request.
- [ ] 8.2 `connect`: discovery (7.3), the refusals before the start (4.1, 4.3), the `paid`
  refusal without the signed `payments` entry and of a configured origin other than the
  signed one (D5), the start with a fresh client key, the user code and verification URI
  printed and nothing secret, polling, redeem, install (4.2), the checks (5), and the
  `installed` acknowledgement, every request written ahead (4.5). `connect --resume`
  continues by 4.5's rules.
- [ ] 8.3 `connect verify`: the status read through the administrator client, refused
  before contacting anything without an administrator identity; `verified` only when the
  status names this connection and every check passes; a definitive failure as D2's table
  defines it rolls back (4.4), restoring a replacement's predecessor first, then writes and
  sends the disconnect (`disconnecting`), its report telling the seller to restart where
  status named the connection; every other failure changes nothing and leaves `verifying`.
- [ ] 8.4 `connect --replace` (D10): `replaces` the current connection, installs over its
  values with the operation's backup, and rolls back on a check failing before `installed`.
- [ ] 8.5 `disconnect --connection <id>` (D10): refused without `--connection` or with an
  id the marker does not name; a preview without `--apply`; with `--apply` the signed
  disconnect first, then removal of only the values whose `owns` digest still matches,
  naming any the seller changed; nothing local changes when the service is unreachable.
- [ ] 8.6 Register `connect` (with `verify`) and `disconnect` in both CLIs.
- [ ] 8.7 Verify 8.1–8.6 with application integration cases in both CLIs against the
  double, with VM and bare-metal fixtures, as D15 lists them: missing, expired and denied
  approval; a `started` operation resumed after more than ten minutes that keeps polling
  and reports the provider's expiry; an interrupted start; a lost redeem reply; an
  interrupted install; a lost acknowledgement; a resume past the window before `installed`;
  a lost `installed` reply resumed past the window; a lost `verified` reply; a resume in
  `verifying` past the window; a definitive failure after `installed` rolled back then
  disconnected, telling the seller to restart; an unknown check result, a Payments 500 and
  a wrong-account 403 at `verify` each changing nothing; a disconnect resumed after no
  answer; a rollback after the seller edited the overlay; a duplicate acknowledgement; a
  failed replacement; an unreadable configuration, an unwritable overlay and an
  unresolvable `ca_bundle_path`, each refused before the start; a chart seller's rendered
  `storefront.json` as `--config`; `verify` with no administrator identity refused and an
  unlisted storefront principal answered 403; a bare `disconnect` and a mismatched
  `--connection` changing nothing; `disconnect --connection <id> --apply`; a `paid`
  connect refused without the signed `payments` entry; and, after every case, no listing
  written to any registry (D13).
- [ ] 8.8 Verify the section: 8.7's suites pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none; no lane runs the connection service, and none is owed (D15).

## 9. The payout hold

Delivers the `authority` blocker kind, publication ruling a mechanism out on it, the
`payout-status-probe` loop supplied by the client kit and registered by both compositions
for a `paid` marker, and Arkhai payments' readiness reading its last result (D6, D7, D14;
`settlement-configuration`, "A connected paid storefront holds Arkhai payments on payout
readiness" and the modified "Readiness blockers state their kind"; `storefront-publication`,
the modified "A compute candidate with no settlement option yields no listing").

- [ ] 9.1 Add the kind `authority` to the settlement runtime's blocker kinds
  (`kit/settlement-runtime/src/market_settlement_runtime/`), reported by status; and rule a
  mechanism out on it in publication's classification, as a configuration blocker is
  (the compute storefronts' no-settlement-option classification in `kit/capacity-publication`
  or `core/storefront`, wherever it reads blocker kinds). Verify with unit tests: an
  `authority` blocker rules its mechanism out; a `reachability` one still holds.
- [ ] 9.2 The probe in the client kit: each step resolves the service through 7.3 (keeping
  a verified document until its validity ends), requests payout status signed by the
  storefront's principal with every call bounded by `payout_probe_timeout_seconds`,
  verifies the answer, and keeps it with the instant taken from an injected clock; the
  timer steps once per `payout_probe_interval_seconds` and a timeout plus
  `payout_clock_margin_seconds` before a held `ready` stops being trusted, never sooner
  than one interval after the last step. Verify with unit tests on an injected clock: the
  schedule, the floor, and every result kind.
- [ ] 9.3 Arkhai payments readiness reads the probe's last result through the readiness
  resources (`kit/arkhai-payments/src/market_arkhai_payments/settlement_config.py`), calls
  nothing, and states `payout_not_ready`'s kind by cause as D6's table gives it, with the
  short-validity `reachability` code; no marker or `introductions` reads nothing.
- [ ] 9.4 Register `payout-status-probe` in both compositions only for a `paid` marker
  (`market_storefront/lifecycle_steps.py`, `arkhai_bare_metal_storefront/lifecycle_steps.py`),
  with the pause and explicit step every storefront loop has, and hand its last result to
  readiness.
- [ ] 9.5 Verify 9.2–9.4 with integration cases in both storefronts, with an injected
  clock and explicit steps, as D15 lists them: pending to ready; ready to expired, read as
  `reachability` with the loops held or not; a `ready` expired by the margin; a renewal
  completing before trust ends; a `ready` shorter than the timeout and twice the margin
  (no step sooner than one interval, the short-validity code); an outage to recovery with
  the preflight calling nothing; a `paid` marker, an `introductions` marker, no marker and
  an unresolvable document; a published paid-only listing closing on `pending` and held
  when the service stops answering, contact options still publishing.
- [ ] 9.6 Verify the section: 9.1–9.5's suites pass, `make check-architecture` passes, and
  `change-workflow run pre-commit connect-compute-storefront-cli` reports no failure.
  End-to-end: `e2e_vm_payment_purchase`, `e2e_vm_recurring_purchase` and
  `e2e_credits_payment_deal` exercise Arkhai payments readiness for storefronts with no
  connection, which must be unchanged; none exercises the hold, and none is owed (D15).

## 10. The acceptance gate

Delivers the refusal of an Arkhai payments acceptance without a current `ready` status, as
a typed retryable refusal answered 503 `payout_not_ready` (D6; `settlement-configuration`,
"A connected paid storefront accepts no Arkhai payments deal without current payout
readiness").

- [ ] 10.1 Add the retryable refusal beside `NegotiationUnavailableError` in
  `kit/negotiation-runtime/src/market_negotiation_runtime/runtime.py`; answer it 503 with
  `error` `payout_not_ready`, the deal's mechanism and the hint, the negotiation left open,
  in the VM `controllers/negotiate_controller.py` and the bare-metal `api.py`; classify it
  in `core/storefront-client` as retryable by a new acceptance request.
- [ ] 10.2 Each composition's acceptance hook reads the probe's last result synchronously
  and raises the refusal for an Arkhai payments deal without a trusted `ready`, a signed
  `pending` and an unknown status alike; every other mechanism and every storefront without
  a `paid` marker unchanged.
- [ ] 10.3 Verify with integration cases in both storefronts: a held listing's paid
  acceptance refused during an outage; `pending` answered exactly as unknown; after a step
  reads a fresh `ready`, an exact retry answered the same recorded 503 while a new request
  is accepted; an expired `ready` refused; a storefront with no connection unchanged; and
  the storefront client's classification.
- [ ] 10.4 Verify the section: 10.3's suites pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: `e2e_vm_payment_purchase`, `e2e_buy` and `e2e_bare_metal_deal` exercise
  acceptance at storefronts with no connection, unchanged; none exercises the refusal, and
  none is owed (D15).

## 11. `check --report`

Delivers the report of `check`'s result as the storefront's claim, its one write, and the
payout check through the probe (D9; `seller-connection`, "Readiness is checked without
writing and reported as the storefront's claim").

- [ ] 11.1 With `--report`, for a connected storefront, send the result as
  `arkhai.storefront-connection-checks.v1` through 7.4's client; `report` is `sent`,
  `failed` with its code, or `not_run` with no connection; exit 1 on a failed report,
  printing every check. Supply the `payout` check from 9.2's probe run once. Verify with
  application integration cases in both CLIs against 8.1's double: an `introductions`
  storefront's report sent with `payments`, `mediation` and `payout` `not_run`; a bare
  `check` sending nothing; a report refused or unanswered with every check printed.
- [ ] 11.2 Verify the section: 11.1's suites pass, and `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none, and none is owed (D15).

## 12. The seller documents

Delivers the seller's procedures for connecting (D1, D9, D10, D14), written once the
behaviour is proven.

- [ ] 12.1 `docs/seller-quickstart.md`, "2. Configure", and
  `docs/bare-metal-seller-quickstart.md`, "Prepare service credentials": the
  `[StorefrontConnection]` section; where the CLI runs in each deployment — the one-off
  `docker compose run --rm` mounting the overlay writable, and for the chart the export of
  the Secrets' files, the release's rendered `storefront.json` as `--config`, the one-off
  `docker run` of the release's image and loading the written overlay back into its Secret;
  `connect`, the restart, `connect verify`, `check --report` as the seller's reporting
  step, replace and `disconnect --connection <id> --apply`; and, for the VM Compose stack,
  creating the overlay from its `.example` and setting `SELLER_SECRETS_FILE`, which an
  operator updating the stack must do. Verify every command they give against 8.7's and
  11.1's cases, and `make check-doc-citations CHANGE=connect-compute-storefront-cli`.
- [ ] 12.2 Verify the section: `change-workflow run pre-commit
  connect-compute-storefront-cli` reports no failure.
  End-to-end: none.

## 13. Closeout

- [ ] 13.1 Comment hygiene: run `make check-comment-hygiene` over the change's diff and
  remove any comment that narrates the change or names a task, section or decision.
- [ ] 13.2 Import placement: confirm every import the change added is at module level, or
  name the reason for each that is not.
- [ ] 13.3 Documentation compliance: re-check D1–D16 against `openspec/README.md`'s
  "Documentation placement" and each destination below.
- [ ] 13.4 Narrative compression: shorten the completed tasks' notes to final behaviour.
- [ ] 13.5 Roadmap currency: no goal or gap row of `docs/development/ROADMAP.md` names this
  change; confirm none should, or record what it closes.
- [ ] 13.6 Campaign index currency: update this change's row in
  `openspec/changes/README.md` (no campaign) to the closeout's state, and run `make
  check-change-index`.
- [ ] 13.7 Packaging (`openspec/README.md`, "Packaging"): run `make check-packaging` and
  resolve every failure, then `make check-architecture-change
  CHANGE=connect-compute-storefront-cli`, which must find no exception row this change
  owns.
- [ ] 13.8 End-to-end pipeline (`openspec/README.md`, "End-to-end pipeline"): record the
  pipeline run the latest passing validation gathered, its result, and the scenarios named
  on the sections' `End-to-end:` lines.
- [ ] 13.9 Promotion: write the design-promotion record and promote each decision to its
  destination, then run `make check-spec-index CHANGE=connect-compute-storefront-cli`:
  - D1, D2, D5, D8, D9, D10, D12, D13: `openspec/specs/seller-connection/spec.md`, written by
    the archive from the delta.
  - D1, D2, D4, D8, D11: the capability's new companion, an `architecture.md` beside that
    `spec.md` — sections on the overlay installation and its rollback, the two-phase
    acknowledgement, the vendored fixture, the state record, and the placement;
    `openspec/specs/README.md` gains the capability's row, naming its spec and companion.
  - D7: a new `configuration.md` beside that `spec.md`, the `[StorefrontConnection]` section
    with every key and default.
  - D3: `openspec/specs/registry-discovery/spec.md` (the archive) and its
    `architecture.md`, "Write admission".
  - D6: `openspec/specs/settlement-configuration/spec.md` (the archive), its
    `configuration.md` (the probe's settings and `payout_not_ready`), and its
    `architecture.md`, "Readiness, publication, and selection" (the `authority` kind and the
    probe beside the chain probe); `openspec/specs/storefront-publication/spec.md` (the
    archive) and its `architecture.md`, "Holding or closing a listing the storefront cannot
    fully derive".
  - D11: `docs/development/ARCHITECTURE.md`, "Kit areas", the client kit among the thin
    client kits.
  - D15: `docs/development/TESTING.md`, "Private Service Dependencies", the connection
    service's double.
  - D9, D10 and D1's procedures are already in the seller quickstarts (12.1).
  - D14, D16: no permanent destination.
- [ ] 13.10 Guidance placement: the change adds no guidance; run `make check-guidance`.
- [ ] 13.11 Documentation citations: run `make check-doc-citations
  CHANGE=connect-compute-storefront-cli` and resolve every citation it reports.
- [ ] 13.12 Archival: `change-workflow openspec archive connect-compute-storefront-cli`,
  merging the `seller-connection`, `registry-discovery`, `settlement-configuration` and
  `storefront-publication` deltas, and confirm strict validation passes.
