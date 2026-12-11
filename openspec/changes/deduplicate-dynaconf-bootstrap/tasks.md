## 1. Characterize current behavior

- [x] 1.1 Record the provisioning and e2e bootstrap inventory in `openspec/changes/deduplicate-dynaconf-bootstrap/design.md`, including roots, profile parsing, include order, prefixes, nested separators, dotenv/secrets handling, missing-file behavior, merge flags, validators, wrappers, helpers, and the absence of the stale provisioning storefront fallback.
- [x] 1.2 Add initial post-extraction consumer characterization coverage: extend `provisioning/compute/service/tests/unit/test_config.py` and add `e2e-tests/tests/unit/test_settings_loader.py` to exercise profile/include policy, nested environment overrides, dotenv/secrets participation, and existing wrapper/helper state. Review found that these tests reconstructed the shared-loader invocation and therefore did not independently prove the composition-root environment plumbing or a retained old/new parity oracle.

## 2. Extract shared construction

- [x] 2.1 Add `kit/config/src/market_config/dynaconf_bootstrap.py` with an immutable loader-options contract plus pure profile/include resolution helpers and a Dynaconf builder. Export the public contract from `kit/config/src/market_config/__init__.py`; keep all consumer imports out of kit.
- [x] 2.2 Add focused shared unit coverage in `kit/config/tests/unit/test_dynaconf_bootstrap.py` for profile parsing, ordered include construction, missing-include filtering/preservation, constructor options, and nested-separator compatibility. Add Dynaconf to `kit/config/pyproject.toml` and regenerate `kit/config/uv.lock` without unrelated dependency drift.
- [x] 2.3 Migrate `provisioning/compute/service/src/compute_provisioning_service/config.py` to the shared builder while retaining the `Settings` wrapper and current public globals. Add `arkhai-kit-config` to the service `Makefile` reinit package list so the rebuilt wheel is actually refreshed; keep its direct runtime dependency set otherwise unchanged and refresh `provisioning/compute/service/uv.lock` only if rebuilt wheel metadata requires it.
- [x] 2.4 Migrate `e2e-tests/src/e2e_harness/settings.py` to the shared builder while retaining `Validator`, `validate_all()`, `active_profiles()`, and `config_directory()`. Add `arkhai-kit-config` as a direct e2e dependency instead of relying on transitive installation; keep `.secrets.toml`, project `.env`, and pass-through missing includes unchanged and refresh `e2e-tests/uv.lock` without unrelated dependency drift.
- [x] 2.5 Build `arkhai-kit-config` into `.dist`, verify the wheel declares Dynaconf, reinstall the rebuilt wheel into both consumers using their existing wheel-only Make/uv flows, and run the available behavior-characterization fixtures. Verification built `arkhai_kit_config-0.1.2-py3-none-any.whl` with `market_config/dynaconf_bootstrap.py` and `dynaconf>=3.0.0`; provisioning and e2e reinit both installed `arkhai-kit-config==0.1.2`, and the focused post-extraction fixtures pass under those environments. No retained pre-cutover implementation was executed as a parity oracle.

## 3. Verify and promote

- [x] 3.1 Run `kit/config` unit tests; compute-provisioning config/unit and startup-relevant integration tests; e2e settings/unit tests; and wheel/install/lock checks. Run profile-based integration checks that are locally available, and disclose any deployment/system suites that cannot run in this environment. Final repository-standard verification: kit/config 134 passed; provisioning 632 unit and 215 integration tests passed under `ACTIVE_PROFILES=mock`; e2e focused settings 2 passed and full unit suite 236 passed under the local profile; all three `uv lock --check` commands passed. The full deployment/system e2e suite was not run because this refactor's planned evidence is satisfied by wheel-installed unit and locally available profile/integration coverage.
- [x] 3.2 Promote the shared bootstrap contract and preserved compute-provisioning/e2e semantics to `openspec/specs/deployment-state/spec.md` and the foundation/composition rationale to `openspec/specs/deployment-state/architecture.md`. Scope the permanent contract to these migrated consumers; the API-credit service remains out of scope. No repository-wide `ARCHITECTURE.md` edit is expected because the existing package-layer rule already classifies configuration as a foundation capability.
  Archival uses `--skip-specs`: this task synchronized the specification by hand.
- [x] 3.3 Update `openspec/changes/deduplicate-dynaconf-bootstrap/design.md` with the design-promotion record and final validation evidence; scan the two consumers for obsolete duplicate profile/include constructors; run strict OpenSpec validation when the repository tool is available. The active change passes `npx @fission-ai/openspec@latest validate deduplicate-dynaconf-bootstrap --strict`; repository-wide `validate --all --strict` reports 76 passed and 11 failures in other active changes, so those baseline failures are deferred outside this change.

## 4. Closeout before the review follow-up

- [x] 4.1 Complete the plan closeout required by `arkhai-change-workflow`'s guidance, "Closeout": (1) run `make check-comment-hygiene` and directly review touched comments/docstrings for present-intent wording; (2) review every local import added or touched by this change and move it to module scope when safe, verifying any necessary local import against the real suite; (3) re-check every accepted design decision against documentation ownership and cross-reference rules; (4) compress completed task notes to final behavior, material validation, unresolved/deferred work, and permanent-documentation destinations while preserving any useful rationale in `design.md`; (5) update `docs/development/ROADMAP.md` if this change affects a roadmap goal, otherwise record explicitly in the design-promotion record that it has no roadmap impact; and (6) complete the design-promotion record for every material decision. Closeout passes: comment hygiene and `git diff --check` are clean; touched imports are covered by the repository-standard suites; documentation ownership, roadmap no-impact, task narrative compression, and the complete design-promotion record were rechecked.

## 5. Review follow-up: strengthen the boundary evidence

- [x] 5.1 Add a real consumer bootstrap seam in `provisioning/compute/service/src/compute_provisioning_service/config.py` and `e2e-tests/src/e2e_harness/settings.py`: each now defines `_load_bootstrap(environ: Mapping[str, str]) -> DynaconfBootstrapResult`, module initialization passes `os.environ`, and tests call that seam with controlled `CONFIG_DIRECTORY` / `ACTIVE_PROFILES` mappings instead of reconstructing `load_dynaconf(...)`. Consumer wrappers, validators, prefixes, settings/secrets behavior, and missing-include policy remain local; task 5.2 records the approved removal of the inert provisioning dotenv constructor option.
- [x] 5.2 Strengthen layered-behavior characterization in `provisioning/compute/service/tests/unit/test_config.py` and `e2e-tests/tests/unit/test_settings_loader.py`: fixtures now use overlapping adjacent-layer keys to characterize settings → secrets (e2e only) → base → first profile → second profile ordering independently from environment overrides, exercise e2e project `.env` at environment precedence, exercise provisioning normal `.env` discovery, and preserve the distinct missing-include outcomes. Design review established that already-exported environment wins over dotenv and that provisioning's copied `dotenv_files=(".env", ".env.local")` argument is unsupported/inert; the shared/provisioning option was removed and the provisioning fixture asserts `.env.local` is not loaded. No duplicate pre-extraction constructor is retained.
- [x] 5.3 Narrow the published bootstrap surface in `kit/config/src/market_config/__init__.py` so only `DynaconfBootstrapOptions`, `DynaconfBootstrapResult`, and `load_dynaconf` are re-exported at top level; profile/config/include helpers remain available from `market_config.dynaconf_bootstrap`. Repository search found no consumer of the removed top-level helper exports.
- [x] 5.4 Promote the configuration-resolution ownership boundary to `docs/development/DEPLOYMENT_AND_CONFIG.md`: the guide now distinguishes shared `arkhai-kit-config` construction from composition-root resolver/policy ownership and documents dotenv as environment-layer input, including e2e project `.env` and provisioning normal `.env` discovery without `.env.local`. The deployment-state spec/architecture and design-promotion record carry the detailed subsystem contract/rationale; `docs/development/ARCHITECTURE.md` remains unchanged because the existing foundation-layer rule is sufficient.
- [ ] 5.5 Re-run boundary validation after 5.1-5.4: rebuild `arkhai-kit-config` into `.dist`, inspect its wheel metadata/content, reinstall it through the provisioning and e2e `reinit`, run `make -C kit/config test`, `make -C provisioning/compute/service test-unit`, `make -C provisioning/compute/service test-integration`, `make -C e2e-tests test PYTEST_ARGS="tests/unit/test_settings_loader.py"`, `make -C e2e-tests test PYTEST_ARGS="tests/unit"`, and `uv lock --check` from `kit/config`, `provisioning/compute/service`, and `e2e-tests`. Run the configured e2e type check with `cd e2e-tests && uv run mypy src/settings.py`; record that kit/config and compute provisioning have no configured mypy target/dependency rather than introducing an ad hoc type-checking toolchain. Run `npx @fission-ai/openspec@latest validate deduplicate-dynaconf-bootstrap --strict` and disclose repository-wide `validate --all --strict` baseline failures separately. The deployed multi-service/system e2e suite remains non-required for this configuration-only refactor. The pre-existing raw happy-path HTTP helpers in provisioning integration tests remain explicitly out of scope; passing integration tests are broad regression evidence, not a claim of exhaustive typed-client contract coverage. Local sandbox evidence after implementation: changed Python sources/tests compile; scoped searches find no removed top-level helper consumers, no shared/provisioning `dotenv_files`, no direct consumer `Dynaconf(...)`, and no duplicate consumer profile splitting; all three `uv lock --check --offline` commands pass; `make check-comment-hygiene` passes. Repository-standard execution remains unverified here: `make dist` cannot fetch build dependencies, focused pytest cannot import uncached Dynaconf, e2e mypy cannot resolve the missing internal `.dist` wheelhouse, and OpenSpec CLI download times out. Run the planned commands in the maintainer environment before marking this task complete.
- [ ] 5.6 **Comment hygiene and import placement, before the pre-closeout review.** Run
      `make check-comment-hygiene` and read the comments this change added for any that
      narrate the review or migration that introduced them; move each import the change
      added to module level unless a verified circular import or a recorded lazy-load
      reason keeps it local. Closeout only confirms both.

## 6. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in `openspec/README.md#this-repositorys-closeout-parts`.

- [ ] 6.1 **Comment hygiene — confirm.** Run `make check-comment-hygiene`, and read
      the comments this change added, including those tasks 5.1–5.4 touched, for any
      that narrate the review or migration that introduced them. Do not edit code here:
      anything to rewrite returns the change to implementation. An implementation-side
      review already rechecked comment and docstring intent.
- [ ] 6.2 **Import placement — confirm.** Check the imports this change added, including
      the follow-up's, for any still local without a recorded reason. One that should
      move returns the change to implementation. An implementation-side review already
      rechecked module-scope placement.
- [ ] 6.3 **Documentation compliance.** Re-check this change's accepted decisions
      against `openspec/README.md`'s placement rules, and the permanent documents
      against the code they describe, including
      `docs/development/DEPLOYMENT_AND_CONFIG.md`.
- [ ] 6.4 **Narrative compression.** Compress completed-task notes to final behavior,
      material validation evidence, unresolved or deferred work, and
      permanent-documentation destinations, moving durable rationale into `design.md`
      first.
- [ ] 6.5 **Roadmap currency.** Update the affected goal's current state and gap
      mapping in `docs/development/ROADMAP.md`, or record that no goal is affected.
      Expected: retain the existing explicit no-impact disposition unless the
      follow-up changes it.
- [ ] 6.6 **Campaign index currency.** Update this change's row, and its campaign's
      dependency graph, in `openspec/changes/README.md`, or record that both are
      unchanged. Other rows' `Depends on` are left alone: archive cleanup releases
      dependents after the closeout gate.
- [ ] 6.7 **Packaging.** Run `make check-packaging` and resolve every failure it
      reports (a failure needing a code or lock change returns the change to
      implementation), then `make check-architecture-change
      CHANGE=deduplicate-dynaconf-bootstrap`: the change owns an exception row in
      `docs/development/ARCHITECTURE.toml`, which must be gone, with its edge, before
      archival.
- [ ] 6.8 **End-to-end pipeline.** Record the passing run the latest validation names,
      its result, and the scenarios that exercise this change, or an explicit blocker
      naming its cause and the change that owns it, with the validations it gates
      treated as unrun. Closeout is gated on task 5.5's real-suite, type, and OpenSpec
      evidence.
- [ ] 6.9 **Promotion.** Write the permanent documents this change owes —
      `openspec/specs/deployment-state/architecture.md` (3.2) and
      `docs/development/DEPLOYMENT_AND_CONFIG.md` (5.4), rechecked against the
      follow-up; `docs/development/ARCHITECTURE.md` stays unchanged — and complete the
      design-promotion record. `openspec/specs/deployment-state/spec.md` was
      synchronized by hand in 3.2, so the archive in 6.11 does not write it; the record
      names it all the same.
- [ ] 6.10 **Documentation citations.** After promotion, run
      `make check-doc-citations CHANGE=deduplicate-dynaconf-bootstrap` and resolve every
      match, then `openspec validate deduplicate-dynaconf-bootstrap --strict`.
- [ ] 6.11 **Archival.** Last, once every other part is checked: `openspec archive
      deduplicate-dynaconf-bootstrap -y --skip-specs` moves the change under
      `openspec/changes/archive/` without re-applying the deltas 3.2 synchronized by
      hand; point the index row at the archived directory, and run
      `openspec validate --specs --strict`.
