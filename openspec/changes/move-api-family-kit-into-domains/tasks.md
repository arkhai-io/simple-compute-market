# Tasks — move-api-family-kit-into-domains

Sections 1 and 2 are the move; sections 3 to 6 are the fixes. A specification,
guidance, or the architecture description names no change
(`docs/guidance/engineering/documentation.md`, "Specifications, guidance, the
architecture description and handbooks name no change"), so every task that
writes one states the fact without the pointer.

This change's dependency on `compose-api-family-kit`, which is archived on this
branch, is released.

## 1. The family at `domains/api`, read as a family only there

Delivers D1: the tree, the rules, the build, the continuous-integration job,
the manifest, and every test that reaches the family by path. Touches
`ce88bb501^:kit/api` (moved whole), `scripts/architecture.py`,
`scripts/tests/test_architecture.py`, `docs/development/ARCHITECTURE.toml`,
`kit/Makefile`, `domains/Makefile`, `.github/workflows/tests.yml`,
`manifests/release-components.json`, and tests under `domains/apicredits`,
`domains/inference`, and `tools/issue-discovery`.

- [x] 1.1 Remove the ignored `domains/api` directory of stale environments and
      caches, on the owner's word, then `git mv` the family from `ce88bb501^:kit/api` to `domains/api` (D1).
      Verify: `git ls-files` lists nothing at the old path, `git ls-files domains/api`
      lists the family, and `domains/api` holds no `api` directory of its own.
      *Note:* done. 262 tracked files moved; `git ls-files` lists nothing at
      the old path and `domains/api` holds no `api` directory of its own. The ignored `domains/api`
      held environments and caches only (787 MB, no tracked file). The
      family's ignored `.venv` directories moved with it, carrying absolute
      paths to `ce88bb501^:kit/api`, so `uv run` could not spawn `pytest`; they were
      removed and rebuilt by each project's `reinit`.
- [x] 1.2 `docs/development/ARCHITECTURE.toml`: the `api` family's `directory`
      is `domains/api`. `scripts/architecture.py`: `read_path` reads a family
      only under `domains/`, as the branch this change lands on has it.
      `scripts/tests/test_architecture.py`: remove
      `test_a_family_under_kit_is_read_as_its_family` (D1). Verify: `make
      check-architecture` passes with no new exception or override row, and
      `make test-release-tooling TESTS=scripts/tests/test_architecture.py`
      passes.
      *Note:* `scripts/architecture.py` and its test are restored to the
      landing branch's bytes (`git diff origin/dev` empty for both). `make
      check-architecture` holds the layer, scope, dependency, and kind rules
      with no new row; 61 cases pass.
- [x] 1.3 Move the family's `dist-api*` and `test-api*` recipes from
      `kit/Makefile` to `domains/Makefile`, with the wheelhouse variable they
      use; add them to `domains/Makefile`'s `.PHONY`, `dist-release`, and
      `test`; remove them, `test-api` from `test`, the `dist-api*` targets from
      `dist-ci`, `API_DIST_DIR`, and the comments naming them from
      `kit/Makefile` (D1). Verify: `make -C domains -n test` names `test-api`,
      `make -C kit -n test` does not, and `make dist` builds the twelve family
      wheels.
      *Note:* `kit/Makefile` is restored to the landing branch's bytes. The
      recipes use `domains/Makefile`'s own `DIST_DIR`, already absolute, so
      `API_DIST_DIR` is not carried over; that file already exports the
      Python version and build constraint the family's recipes needed. The
      family's wheels precede the API-credits and inference wheels in
      `dist-release`, and `test-api` precedes `test-apicredits` in `test`.
      `make -C domains -n test` runs the family's thirteen recipe lines;
      `make -C kit -n test` names none; `make dist-clean && make dist` built
      the twelve.
- [x] 1.4 `.github/workflows/tests.yml`: the Node and Rust installs and the
      Rust cache's `workspaces` follow the family to the job that runs the
      domain tests, with the comment above them (D1). Verify: the conditions
      name the domain target and the cache names `domains/api/gate-ports/rust`.
      *Note:* the three steps and their comment now match the landing
      branch's shape, with the cache at `domains/api/gate-ports/rust`,
      checked by reading; no test reads a step's condition or the cache's
      workspace, so the dispatched run 1.8 owes is what shows them working.
      `test_tests_workflow.py` and `test_workflow_targets.py`, which hold the
      matrix equal to `make test`'s targets: 10 passed.
- [x] 1.5 `manifests/release-components.json`: the twelve family `path` values
      (D1). Verify: `make check-release-components` passes.
      *Note:* twelve paths rewritten; `make check-release-components`
      passes.
- [x] 1.6 Tests that build the family's path from separate words:
      `domains/apicredits/tests/conftest_wheels.py`,
      `domains/inference/tests/conftest_wheels.py`,
      `domains/apicredits/service/tests/integration/test_compat_baseline.py`,
      `domains/apicredits/tests/test_issuance_pins.py`,
      `domains/apicredits/storefront/tests/unit/test_issuance_pins.py`, and the
      family's `tests/integration/test_distribution.py`; and
      `tools/issue-discovery/tests/test_bootstrap.py`, which runs a recipe in
      the family's directory (D1). Verify: each named suite passes from the new
      path.
      *Note:* a tree-wide search for the path written whole or as `"kit" /
      "api"` found exactly these seven files. The six Python tests pass in
      the suites 1.8 names. The issue-discovery bootstrap suite did not run:
      on this Mac 15 of its 18 cases fail in a fixture asserting `getent`, a
      Linux tool, before any test body, and the local end-to-end image has
      `getent` but no `make`, which the cases calling the edited line need.
      The suite is in no CI matrix (design, "Notes for planning"), so no
      validation runs it either: the edited line is unexercised. Running the
      recipe by hand under the real `PATH` exits 0, which is not the test's
      faked environment.
- [x] 1.7 Lines inside the family that name its own path: the gate ports'
      READMEs and source comments, the TypeScript gate's `package.json`
      `repository.directory` and `homepage`, and the gate's module docstrings
      (D1). Verify: `git grep -n` finds the old path nowhere in `domains/api`.
      *Note:* nine files; `git grep -n` finds the old path nowhere in
      `domains/api`.
- [x] 1.8 Verification. `make dist-clean && make dist && make lock`, then
      reinstall each dependent's environment; the twelve locks are unchanged
      but for their path. Family suites, unit and library integration:
      `make -C domains test-api`. Domain suites, unit and application
      integration: `make -C domains test-apicredits test-inference`. `make
      check-packaging`.
      End-to-end: `e2e_credits_deal` on the API-credit lane and
      `e2e_inference_deal` on the inference lane exercise the family's code
      from its new path; no scenario is added.
      *Note:* `make dist-clean && make dist && make lock` passed and changed
      no lock: each records the wheelhouse by a relative path whose depth
      the move keeps. Family, unit and library integration, `make -C
      domains test-api`: twelve Python suites, 786 passed; the Rust port 10
      passed; the TypeScript port's check passed. Domain, unit and
      application integration, `make -C domains test-apicredits
      test-inference`: 471 and 358 passed, five suites each. `make
      check-packaging` passed. `change-workflow run pre-commit --base
      origin/dev`: the relock and every repository check passed; its `make
      test` stopped at the bare-metal provisioning IaC suites, which read
      `/proc/self/fdinfo` and fail on macOS on the landing branch too,
      before it reached the family. End-to-end scenarios confirmed as the
      plan names them: `e2e_credits_deal` and `e2e_inference_deal` install
      the family's wheels, built from the new path; neither was run here,
      and no scenario is added.
      Owed by validation (ci tests.yml): job `test · test-domains` — the
      Node and Rust installs and the Rust cache of
      `domains/api/gate-ports/rust` run, and `make test-domains` runs the
      family's Python suites, the TypeScript port's check, and the Rust
      port's `cargo test`, each passing.

## 2. Documents and citations follow the move

Delivers D1's permanent wording and D6. Touches
`docs/guidance/repository/package-layers.md`,
`docs/development/ARCHITECTURE.md` and its `diagrams/domain-anatomy` source and
export, `docs/development/ROADMAP.md` (the kit goal's path),
`docs/guidance/repository/published-packages.md`, `contract-conformance.md`,
and `migrations-at-startup.md`, the specifications' evidence sections and
companions that cite the path, and the active changes' documents that cite it.

- [x] 2.1 `docs/guidance/repository/package-layers.md`, "Scope": a package
      several domains of a family share goes under the family's directory, and
      `kit/` holds no specialization; the sentences placing the api family
      under `kit/` go (D1). Verify: the paragraph names `domains/api` and
      `domains/compute` under one rule.
      *Note:* the paragraph places a package several domains of a family
      share under the family's directory, naming `domains/api` and
      `domains/compute`, and says `kit/` holds no specialization; the
      sentences placing a family kit under `kit/` are gone.
- [x] 2.2 `docs/development/ARCHITECTURE.md`, "Package and dependency layers"
      and "Family kits": the vocabulary paragraph and the distribution table
      name `domains/api`, and the count of distributions matches the tree; the
      domain-anatomy diagram's source and its export carry the new labels (D1).
      Verify: `git grep -n` finds the old path nowhere in `docs`.
      *Note (merge of the landing branch):* that branch's `ARCHITECTURE.md`
      keeps one capability's package detail in the capability's companion, so
      the distribution table and its dependency paragraph moved to
      `openspec/specs/api-family/architecture.md`, "Conceptual model", the
      split rule's trigger sentence to
      `docs/guidance/repository/family-kits.md`, and "Family kits" keeps a
      paragraph naming the family at `domains/api`.
      *Note:* twelve citations in `ARCHITECTURE.md`; the table's eleven
      distributions match the tree. The diagram's label is replaced in
      place in its source and in both places its export carries it, as the
      move under `kit/` replaced it; the box held a longer label before.
      Outside the plan: the box's subtitle named a Python port the
      directory never held, corrected to Rust and TypeScript. The box still
      sits inside the API-credits group, and the family is not drawn;
      redrawing it is recorded as unowned work under the kit goal.
      `git grep -n` finds the old path nowhere in `docs`.
- [x] 2.3 `docs/guidance/repository/published-packages.md`, "Published
      packages" and the npm path it names; `contract-conformance.md`;
      `migrations-at-startup.md`; `docs/development/ROADMAP.md`'s kit goal
      (D1). Verify: `make test-release-tooling
      TESTS=scripts/tests/test_publish_matrix.py` passes.
      *Note:* the published-packages rows already sat in the table's
      domains group. Outside the plan: the roadmap's kit goal counted ten
      kit distributions where the tree holds eleven, the gateway among
      them; corrected beside the path. `test_publish_matrix.py`: 234
      passed.
- [x] 2.4 The evidence sections of `openspec/specs/deployment-state/spec.md`,
      `resource-pool-management/spec.md`, and `storefront-publication/spec.md`,
      and the companions `openspec/specs/api-family/architecture.md` and
      `openspec/specs/inference/architecture.md`: each cited path (D1). The
      requirement text of `api-family`, `market-composition`, and `api-credits`
      is the archive's to write from this change's deltas. Verify: `git grep -n`
      for the old path in `openspec/specs` finds only the three requirements the deltas
      modify.
      *Note:* nineteen citations rewritten; the inference companion cites
      no family path. The seven left are in "API credits composes the api
      family kit", "The api family shares one vocabulary and one kit", and
      "The api family shares one access vocabulary and kit", each a
      requirement the deltas modify.
      *Note (merge of the landing branch):* on the owner's decision, the
      seven lines now name `domains/api`, word for word as the deltas, so
      the search finds nothing in `openspec/specs`; the archive's merge of
      the deltas leaves them unchanged.
- [x] 2.5 The `ce88bb501^:kit/api` citations in the documents of
      `keep-buyer-credentials-private`, `derive-buyer-settlement-inputs`,
      `kit-owned-storefront-auth-and-persistence`,
      `repair-storefront-alkahest-configuration`, and
      `sign-multi-language-credits-middleware`, and in the change index (D6).
      Verify: `git grep -n` for the old path in `openspec/changes`, the archive
      left out, finds only this change's own account of the move.
      *Note:* fourteen citations across the five changes' documents. The
      index's only one is `compose-api-family-kit`'s account of what it
      built, so it reads "now at `domains/api`" rather than rewriting that
      history. The search finds this change's own documents alone.
- [x] 2.6 Verification. `make check-doc-citations` reports no failure it did
      not report before the section; `make check-guidance`;
      `change-workflow run pre-commit move-api-family-kit-into-domains`.
      End-to-end: none exercises a document.
      *Note:* `make check-doc-citations` reports the two failures it
      reported before the section, each a citation of the workflow's
      closeout guidance by a repository path it no longer has, in the task
      lists of `keep-buyer-credentials-private` and
      `derive-buyer-settlement-inputs`, and nothing new. `make
      check-guidance` passes. `change-workflow run pre-commit
      move-api-family-kit-into-domains --base origin/dev` passes: the
      section changes documents only, so only its closing checks ran.
      Nothing is owed by validation.
      *Note (round 1 triage, 02 F1):* D1, the proposal's "What Changes"
      bullet and "Knowledge to promote" line, task 7.9 and the promotion
      record's D1 row named `ARCHITECTURE.md` as stating the placement
      rule, which section 2 states only in `package-layers.md`, "Scope".
      They now name that section as the rule's home and
      `ARCHITECTURE.md`, "Family kits", as the description of the api
      family at `domains/api`. Documents only, so no suite runs; `change-workflow
      run pre-commit move-api-family-kit-into-domains --base origin/dev`
      passes. The fresh-context check found the edits true against both
      documents and no claim left; its three wording corrections ("no
      placement rule", this note's phrasing, the promotion line's
      separators) were made. It also noted that the proposal's D1 line
      omits `openspec/specs/api-credits/spec.md`, which the promotion
      record names; closeout's step 7.9 reads the record, so it is left.

## 3. The authority refuses a pinned key's consumption at another amount

Delivers D4 and the delta requirement "A key is scoped to its first grant".
Touches `domains/api/contracts` and `domains/api/authority`.

- [x] 3.1 `arkhai_api_contracts/refusals.py`: `CHARGE_MISMATCH` beside the
      others and outside `CONSUME_REFUSALS`, whose comment says it holds the
      refusals of a key or its credit; `models.py`: the consume refusal
      model's description says the same (D4). Verify: the contracts unit suite
      and the gate's contract parity test pass unchanged.
      *Note:* the contracts unit suite, 47 passed, and the gate's suite,
      contract parity among it, 108 passed, each unchanged. The authority
      imports `CHARGE_MISMATCH` from the contracts, so the reason is
      declared once; its other reasons keep their own strings, as before.
- [x] 3.2 `arkhai_api_authority/keys_service.py`: `consume` refuses an amount
      other than the first grant's pinned charge, after the not-found, revoked,
      and out-of-scope refusals and before the idempotency lookup and the
      balance check, answering the key's balance and debiting nothing; an
      unpinned key is charged the amount sent. `route_services.py`: the reason
      answers `409` (D4). Verify: unit cases for each scenario of the delta —
      another amount, a revoked pinned key, a replay at another amount, an
      unpinned key — and for a batch carrying one mismatched item.
      *Note:* the scenarios are library-integration cases in
      `tests/integration/test_keys_service.py`, against a real store, not
      unit cases: another amount, another amount beyond the balance (a
      mismatch, not insufficient credits), a key refusal (out of scope,
      then revoked) before a mismatch, a replay at another amount, a batch
      with one mismatched item, and an unpinned key charged three then
      one. The
      `409` mapping is a unit case in `tests/unit/test_route_services.py`.
      *Note (merge of the landing branch):* `consume`, and `consume_batch`
      item by item, take D4's order as amended for 08 F1: unknown key, out
      of scope, a recorded repeat as a duplicate, revoked, `charge_mismatch`
      (a pinned key's changed repeat included), balance. The cases are
      under "The order a consumption is judged in" in
      `tests/integration/test_keys_service.py`.
      `make -C domains test-api-authority`: 101 passed. `change-workflow run
      test-before` on the integration file at `de67cd348`, before the
      beyond-the-balance case was added: the three mismatch cases fail
      there and the key-refusal and unpinned cases
      pass, as they describe behaviour that holds already. `consume` now
      reads the key's first grant on every call, scoped or not, since a
      pinned charge applies to an unscoped caller too.
- [x] 3.3 Application integration: the inference service refuses a signed
      consume of a pinned key at another amount with `409 charge_mismatch`
      through its typed client, and the API-credits service's recorded
      baselines are unchanged (D4). Verify: `make -C domains
      test-inference-service test-apicredits`.
      *Note:* application integration through the service's ASGI app: the
      gate's typed client, `TokensClient`, sees `charge_mismatch` with the
      unchanged balance for a single consume and in place in a batch,
      whose other item is applied. The client does not expose the status,
      and a raw call would break `integration-tests.md`'s "No raw calls",
      so the `409` is shown by the route service's unit case (3.2), not
      at this level. Outside the plan: the existing case that a caller naming no
      scope is refused consumed five credits from a key pinned at three in
      its batch's scoped item; it now consumes three. `make -C domains
      test-inference-service test-apicredits`: 33 passed, and API credits'
      five suites 471 passed, as in round 1, with no baseline fixture
      changed.
- [x] 3.4 Verification. `make -C domains test-api-authority`; the contracts
      and gate suites; `change-workflow run pre-commit
      move-api-family-kit-into-domains`.
      End-to-end: none reaches the refusal, since the gate always sends the
      pinned charge; `e2e_inference_deal` shows a pinned key still charged its
      pinned amount. None is owed.
      *Note:* `make -C domains test-api-authority`: 101 passed; the
      contracts suite 47 and the gate suite 108, unchanged. `change-workflow
      run pre-commit move-api-family-kit-into-domains --base origin/dev`:
      the relock changed no lock and the closing checks passed; its local
      `make test` stopped, as on the landing branch, at the bare-metal
      provisioning IaC suites, which read `/proc/self/fdinfo` and fail on
      macOS. End-to-end confirmed as planned: no scenario reaches the
      refusal, and `e2e_inference_deal`, not run here, charges the pinned
      amount. A dependent of the authority keeps the old refusal until its
      wheel is rebuilt (`make -C domains dist-api-authority`, which
      rebuilds the contracts first) and its environment reinstalled.
      The fresh-context check found a raw call in the inference service's
      application test, removed; no case of a mismatch beyond the balance,
      added; the authority's second declaration of the reason, now
      imported from the contracts; and two overstated notes, corrected.

## 4. The selling library takes the emitter by injection and assembles the settlement composition

Delivers D5 and D7. Touches `domains/api/selling`, the API-credits and
inference storefronts, and `docs/development/ARCHITECTURE.toml`.

- [x] 4.1 `ListingService`, `StorefrontLoops`, and `build_negotiation_runtime`
      take `stage_event` as a required keyword, and `listings.py`,
      `lifecycle.py`, and `negotiation.py` stop importing it from the
      storefront role; each storefront passes the emitter where it constructs
      them (D5). Verify: `git grep -n "core_storefront.stage_log" --
      domains/api/selling/src` finds nothing, and the selling unit suite
      passes with a recorder in its fixtures.
      *Note:* the emitter is a required keyword on the two constructors and
      the builder, placed among the required ones; `git grep -n
      "core_storefront.stage_log" -- domains/api/selling/src` finds
      nothing. The listing fixture's emitter is a `MagicMock`, and the
      first listing case asserts its `token_listing_created` call; the
      loops fixture's is one too, unasserted, since no loop case reaches
      the watchdog's sweep. Each storefront passes the `stage_event` its
      server and container already import, and API credits'
      loop-registration unit case passes a `MagicMock`. Selling, unit and
      library integration: 244 passed.
- [x] 4.2 `docs/development/ARCHITECTURE.toml`: the reason of the exception row
      for `arkhai-api-selling` on `arkhai-core-storefront` no longer lists the
      stage-event log (D5). Verify: `make check-architecture` passes.
      *Note:* the row keeps its owner and the rest of its reason; `make
      check-architecture` passes with no new row.
- [x] 4.3 `arkhai_api_selling/settlement_composition.py`: one builder that
      takes the contributions, stages, domain, database path, settlement
      configuration, the storefront's resources, signer, authority client,
      failure policy, worker identity, servicing interval, and event recorder,
      with an optional dispute policy and dispute interfaces, and returns the
      composition; and the stage-validation function both storefronts repeat
      (D7). The library gains no dependency. Verify: library-integration cases
      build a composition with and without a dispute policy, and assert the
      evidence service trusts only the signer passed.
      *Note:* `build_selling_settlement_composition` takes the settlement
      configuration as the storefront's mapping and resolves it against
      the stages' registry itself, then validates it with every stage
      before it builds any client. Without a dispute policy the
      composition keeps its own default, the empty policy. The new imports,
      `Signer`, `TrustedIdentitySet`, and `IssuanceEvidenceRepository`,
      come from packages the library already depends on. Library
      integration, `tests/integration/test_settlement_composition.py`, over
      a migrated SQLite store and an empty stage table: the resources
      passed are held, not copied; a composition without a dispute policy
      offers the empty one and no interface, and one with a policy
      carries it and its interfaces; evidence the passed signer published
      resolves verified, and evidence another signer published into the
      same store is refused as untrusted; with one stage, whose
      registration is real, the stage validates the resolved
      configuration and its client and servicing are composed, and a
      configuration the stage refuses raises before any client is built.
      The new integration module imports what only this section adds, so `test-before` would show only its collection error and was
      not run.
- [x] 4.4 Each storefront's `settlement_composition.py` builds its own
      resources and calls the library's builder; API credits alone passes the
      dispute policy and the mediation interface.
      `services/fulfillment_service.py` is unchanged in both (D7). Verify:
      the storefronts' application-integration suites pass unchanged.
      *Note:* each storefront keeps `build_storefront_settlement_registry`,
      `validate_mechanism_configuration` (now over the library's stage
      validation), and `record_servicing_event`, gains
      `settlement_resources` for its chain clients, chains, Alkahest
      resources, and probe, and calls the library's builder. Its arguments
      — the resources with the Alkahest stage's, the authority client,
      the servicing interval, and in API credits the dispute policy read
      from settings — are now evaluated before the configuration is
      resolved and validated, where they were built after; so a direct
      caller with several settings wrong may see another error first. The
      servers validate the configuration at startup before composing, as
      before. `services/fulfillment_service.py`
      is unchanged in both. API credits: 471 passed, as in round 1, with
      `test_settlement_events.py` building the composition as the
      storefront does; inference storefront: 77 passed, no test changed.
- [x] 4.5 Verification. `make -C domains test-api-selling test-apicredits
      test-inference-storefront`; `make check-packaging`;
      `change-workflow run pre-commit move-api-family-kit-into-domains`.
      End-to-end: `e2e_credits_deal` and `e2e_inference_deal` settle and
      issue through the builder and record stage events through the injected
      emitter.
      *Note:* `make -C domains test-api-selling test-apicredits
      test-inference-storefront`: 244, 471, and 77 passed, after the
      selling wheel was rebuilt (`make -C domains dist-api-selling`). One
      run failed API credits'
      `test_startup_seed_quota.py::test_the_seed_waits_while_the_credits_service_does_not_answer_its_registration[5xx]`
      on an asyncio "task was destroyed" log record; the module passed
      three reruns and the full suite passed again, so it is recorded as
      intermittent, not diagnosed. `make check-packaging` passed.
      `change-workflow run pre-commit move-api-family-kit-into-domains
      --base origin/dev`: the relock changed no lock and the closing checks
      passed; its local `make test` stopped at the bare-metal provisioning
      IaC suites, as on the landing branch. End-to-end confirmed as
      planned and not run here: both deals compose the settlement
      composition through the library's builder and emit stage events
      through the emitter each storefront injects; no scenario is added.
      The fresh-context check found the stage validation tested only as a
      unit and never inside the builder, now a library-integration case
      with a refusing stage; the empty dispute policy stated in two
      places, now the composition's default alone; lambda doubles for the
      emitter, now `MagicMock`; and two notes that overstated or
      under-recorded, corrected.

## 5. Tests take their doubles through seams, and the family replays its own pin

Delivers D8 and D9. Touches `domains/api/buying-alkahest`,
`domains/api/buying`, `domains/api/tests`, `domains/inference/buyer/tests`,
and `domains/apicredits/tests`.

- [x] 5.1 `AlkahestBuyerStage`: optional keyword collaborators for the two
      seller calls and the chain resolver its settle path uses, each resolved
      when called and falling back to the module's function (D8). Verify: the
      API-credits and inference buyer suites pass unchanged.
      *Note:* `submit_settlement`, `wait_settlement`, and `resolve_chain`
      default to `None` and the resume calls `(collaborator or module
      function)`, so a module-level replacement other tests make still
      takes effect. `make -C domains test-inference-buyer test-apicredits`:
      22 passed, and API credits' five suites 468 passed, three fewer than
      before because the inference-label pin cases left its domain suite
      (5.5); no buyer test changed for this task.
      *Note (round 2 triage, 04 F1):* once the moved case reads the real
      chain configuration, no caller passes `resolve_chain`; it is removed,
      and the stage has the two seller-call collaborators alone. D8, the
      proposal, and the `derive-buyer-settlement-inputs` row say so. The
      API-credits buyer suite 72, the inference buyer suite 22, and the
      Alkahest buying suite 19 passed.
- [x] 5.2 The scope-refusal test moves to the Alkahest buying library's unit
      tests, driving `AlkahestBuyerStage.resume` through those collaborators
      and a settlement resume whose log, buy configuration, and seller
      principals are doubles; it replaces no library name (D8). Verify: it
      fails against the stage without the collaborators
      (`change-workflow run test-before`) and passes with them.
      *Note:* `tests/unit/test_resume.py`, unit: the resume is a subclass
      of the real `SettlementResume` whose `open_log`, `buy_config`, and
      `seller_principals` return doubles, with `MagicMock` collaborators,
      wallet, log, and credential store and an empty user configuration (`XDG_CONFIG_HOME`
      set to a temporary directory) so the chain names no address book;
      `finish` is the real one. It asserts exit status 7, the refusal
      printed once, one submission and one wait, the chain resolved by
      name, and the run ended `failed`. `test-before` at `de67cd348`: it
      fails constructing the stage, `TypeError` on `submit_settlement`,
      which shows the collaborators are absent there, not the behaviour.
      The Alkahest buying unit suite: 19 passed. "Printed once" counts
      the injected console; nothing on this path writes the reason to
      standard error. The address book is still read from the user's
      configuration, steered by `XDG_CONFIG_HOME`, since D8 gives the stage
      no seam for it.
      *Note (round 2 triage, 04 F1):* the case is an integration test,
      since it proves the resume's orchestration (`test-levels.md`):
      `tests/integration/test_resume.py`, driving the real
      `SettlementResume` with only the two seller calls doubled, and the
      chain configuration, wallet, registry trust, and run log read from a
      temporary `buyer.toml` and state directory. It asserts exit status 7,
      the refusal printed once, one submission and one wait, and the
      recorded run's events in order ending `run_ended` with status
      `failed`. The Alkahest buying suite: 19 passed. D8 is amended to
      match.
- [x] 5.3 `efa865c32^:domains/inference/buyer/tests/test_scope_refusal.py`: the delivered
      credential's rows are asserted by calling the settlement resume's
      `finish` with the inference contributions, a memory credential store,
      and a log double (D8). Verify: the module holds no `monkeypatch.setattr`.
      *Note:* unit, calling `finish` directly with the inference buyer's
      `CONTRIBUTIONS`, a `MagicMock` log and credential store; it asserts
      the key, base URL, and model rows and the run ended `ready`. Outside
      the plan: the module imports `rich`, which the inference buyer did
      not declare, so its `dev` group now names `rich>=13.7.0` and its lock
      gains the entry. The
      module holds no `monkeypatch.setattr`. It keeps its path, which the
      design and proposal cite, though its one case is no longer a scope
      refusal; its docstring says what it holds. The delivered credential
      carries no secret, as before, so the store records nothing.
      *Note (round 2 triage, 04 F5):* renamed
      `domains/inference/buyer/tests/test_delivered_credential.py` (git
      mv), its one case being the delivered credential's rows; the design
      and proposal keep the old name as the state they describe. The
      inference buyer suite: 22 passed.
- [x] 5.4 `FileCredentialStore`: optional `replace`, `fsync`, and `open`
      parameters. `tests/unit/test_credentials.py`: each standard-library
      patch becomes a parameter, the patch of a method no code under test
      calls is deleted, and the log failures use a log double or a real
      unwritable path (D8). Verify: the module patches nothing in `os` or on
      `RunLog`, and the buying unit suite passes.
      *Note:* the parameters are keyword-only and default to `os.replace`,
      `os.fsync`, and `os.open`; the opener reaches every open the store
      makes, the component walk included. The failed replace, the failed
      directory sync, the directory that cannot be opened, and the
      concurrent saves pass a `MagicMock` double to the store. The replaced
      `Path.is_symlink`, which the store never calls, is deleted, and with
      it the case it stood in, which was then the same as
      `test_a_symlinked_directory_is_refused`. The three log failures
      replace the run log's file with a directory, which no user's append
      opens, root's included. The module patches nothing in `os` or on
      `RunLog` (`XDG_STATE_HOME` is still set through
      `monkeypatch.setenv`). Buying unit: 70 passed.
- [x] 5.5 The family's `tests/unit/test_issuance_pins.py` replays the
      inference-label case from the recorded fixture, its helper carrying
      accepted terms, the terms digest, and the request charge;
      `domains/apicredits/tests/test_issuance_pins.py` keeps its own cases and
      a writer for those alone. The fixture's bytes do not change (D9).
      Verify: `git diff --stat` shows no change to
      `tests/fixtures/pins/issuance_pins.json`, and both suites pass.
      *Note:* the family's helper builds the request and the evidence body
      with the case's terms, digest, and charge when it records them; the
      inference case is replayed with its recorded canonical request and
      its digest under the API-credits label, and its terms are checked as
      digested and signed but not carried in the body. The API-credits
      file keeps its five cases; its writer builds only `cases` and keeps
      a recorded case set byte for byte. `git diff --stat` shows no change
      to the fixture. Family vocabulary, unit: 80 passed, the pin module
      26; the API-credits domain suite 16.
- [x] 5.6 Verification. `make -C domains test-api-buying
      test-api-buying-alkahest test-api test-inference-buyer test-apicredits`;
      `change-workflow run pre-commit move-api-family-kit-into-domains`.
      End-to-end: `e2e_credits_deal` and `e2e_inference_deal` settle through
      the Alkahest buyer stage with its default collaborators.
      *Note:* after `make -C domains dist-api-buying
      dist-api-buying-alkahest`: `make -C domains test-api` passed every
      family suite (the vocabulary 80, buying 71 then 70, Alkahest buying
      19, and the gate ports' Rust and TypeScript checks among them), and
      `test-inference-buyer test-apicredits` 22 and 468. `change-workflow
      run pre-commit move-api-family-kit-into-domains --base origin/dev`:
      the relock changed only the inference buyer's lock, for `rich`; the
      history-wording check refused a docstring saying "no longer", now
      reworded; its local `make test` stopped at the bare-metal
      provisioning IaC suites, as on the landing branch. End-to-end
      confirmed as planned and not run here; no scenario is added. The
      fresh-context check found the undeclared `rich`, hand-written doubles
      where `testing-python.md` asks for mocks, two docstrings claiming
      more than the code does, the duplicate symlink case, the log cases'
      dependence on a non-root user, and an overstated note, each fixed.
      Declined, for the round's triage: it reads the moved refusal case as
      orchestration that `test-levels.md` proves at library integration,
      with a real run log; D8 and task 5.2 place it at unit, and the
      seller calls it doubles are the stage's external boundary.
      *Note (round 2 triage):* 04 F1 took the integration placement (task
      5.2's note); 04 F2 dropped the unread `marketplace_signer` key and
      its parameter from both storefronts' `settlement_resources`, D7
      reaffirmed; 04 F3 named the inference companion sentence's subject;
      04 F4 restated the delta's two history phrases as current behaviour.
      The API-credits storefront 281 and the inference storefront 77
      passed.

## 6. The roadmap, the notes, and the rows

Delivers D10, D12, the reason D7 states, and D4's consequence for the roadmap. Touches
`docs/development/ROADMAP.md`, `openspec/specs/inference/architecture.md`,
`openspec/changes/README.md`, and two other changes' documents.

- [x] 6.1 `docs/development/ROADMAP.md`, the inference goal: the paragraph
      fixing the campaign's order and recounting a withdrawn approach is
      replaced by its closing pointer to the change index (D10). Verify: the
      goal holds no sentence of sequence.
      *Note:* the paragraph is one sentence pointing to the change index
      for the goal's changes and their readiness; a search of the goal for
      words of order finds none that fixes a delivery order.
- [x] 6.2 `docs/development/ROADMAP.md`, the inference goal's current state:
      the sentence saying the authority's consumption route accepts a variable
      amount says instead that it charges an unpinned key the amount sent and
      refuses a key whose first grant pins a request charge, as every
      inference key's does, at any other amount, so a measured charge needs
      routes of its own (D4; the workflow's closeout part "Roadmap currency").
      Verify: the sentence agrees with the delta requirement "A key is scoped
      to its first grant". The `qualify-inference-market` row's reference to
      its goal's completion test, which D10 also names, is already corrected.
      *Note:* the sentence says the consumption routes, the single and the
      batched, charge an unpinned key the amount sent and refuse a pinned
      key, as every inference key is, at any other amount, so a charge measured from usage needs routes of its
      own; that is the delta's refusal, read against section 3's code.
- [x] 6.3 `openspec/specs/inference/architecture.md`, "Role composition over
      the family kit": inference composes no dispute policy because it settles
      through Alkahest alone and reads no dispute authority (D7). Verify: the
      sentence is present and names no change.
      *Note:* it closes the storefront's paragraph; it names no change.
- [x] 6.4 `openspec/changes/move-escrow-into-alkahest/proposal.md`: a bullet
      naming the three Alkahest buyer modules of the family's buying library,
      the VM buyer's copies, the cycle and the configuration read that keep
      them from the Alkahest kit today, and the question of a buyer-side
      Alkahest kit; and its index row's Notes (D12). Verify: the row and the
      bullet name the same three files.
      *Note:* both name `escrow_selection.py`, `escrow_client.py`, and
      `chains.py`, and the VM buyer's own versions of the first two in
      `domains/vms/buyer`: a copy of `escrow_selection.py` apart from its
      lazy imports, and an `escrow_client.py` that D2 found is not a copy.
      The bullet says the cycle and the configuration read hold only until
      this proposal's own `kit/policy` split and `kit/alkahest` cleanup.
- [x] 6.5 `openspec/changes/kit-owned-storefront-auth-and-persistence/design.md`,
      "Questions to settle before planning": the negotiation service's error
      is an import of the selling library the carve-out places; and its index
      row's Notes (D12). Verify: present in both.
      *Note:* a question in the design names `NegotiationServiceError`
      and its import in `route_services.py` and asks where the carve-out
      places it; the row's Notes name both.
- [x] 6.6 Index rows' Notes: `sign-multi-language-credits-middleware` — the
      ported gates send no key scope and ignore a pinned charge, and the
      TypeScript gate answers an unknown refusal as exhausted credit;
      `keep-buyer-credentials-private` — the parameters section 5 adds to the
      credential store and the rewrite of its test module;
      `derive-buyer-settlement-inputs` — the collaborators section 5 adds to
      the Alkahest buyer stage (D12). Verify: `change-workflow check index`.
      *Note:* the three rows' Notes carry the notes, each naming the
      parameters or collaborators sections 3 and 5 gave the code. The
      gates' note is broader than D12: the Rust gate, read against
      `gate-ports/rust/src/gate.rs`, answers an unknown consume refusal as
      exhausted credit as the TypeScript gate does, and in front of the
      inference authority both answer every request as an invalid key,
      since it refuses their unscoped verify; the row says so and cites the
      requirement both miss.
      `change-workflow check index` passes.
- [x] 6.7 The index's unowned work for the kit goal: add the payments adapter
      the VM and bare-metal buyers each construct in near-identical lines
      (D12). The row saying the API-credit lane has never run against the
      family kit, which D12 also names, left the index with
      `compose-api-family-kit`'s archive cleanup, whose row records the run.
      Verify: `change-workflow check index`.
      *Note:* the row names both buyers' `lifecycle.py`, where each builds
      the `PaymentAdapter`, and gives D12 as its origin; `change-workflow
      check index` passes.
- [x] 6.8 Verification. `make check-doc-citations
      CHANGE=move-api-family-kit-into-domains`; `change-workflow run
      pre-commit move-api-family-kit-into-domains`.
      End-to-end: none exercises a document.
      *Note:* `make check-doc-citations
      CHANGE=move-api-family-kit-into-domains` and `change-workflow check
      index` pass; `change-workflow run pre-commit
      move-api-family-kit-into-domains --base origin/dev` passes, its
      closing checks alone, since the section changes documents only.
      Nothing is owed by validation. The fresh-context check found the
      gates' note wrong about what the TypeScript gate answers in front of
      the inference authority and silent on the Rust gate, the companion
      misquoted, the escrow bullet's two obstacles stated as permanent
      where the same proposal removes both, the VM buyer's modules called
      copies against D2, the new design question stating an answer, the
      roadmap sentence's routes and idempotency key imprecise, and one
      note overstated; each corrected. The goal's remaining dated phrases,
      which D10 does not cover, stay with the index's unowned row on the
      inference goal's dated history.
      *Note (validation 06 triage, 06 V1):* outside the plan. In
      `domains/apicredits/storefront/tests/unit/test_settlement_fulfillment.py`,
      `test_an_uncertain_issuance_leaves_the_deal_open_for_the_redrive` and
      `test_a_listing_changed_after_acceptance_issues_what_the_buyer_accepted`
      waited on an outcome event the coordinator's task sets before it wakes
      servicing, so on a slow runner the task outlived the test's event loop
      and asyncio reported it destroyed inside a later test, which
      `tests.yml` run 46094418018 caught. Both now wait for each task they
      start through the fixture's `on_completion` hook, the redrive test's
      first run included, and the fixture's unused `on_outcome` is removed.
      Shown with every coordinator task slowed after its outcome: the earlier
      tests left 2 and 1 tasks running at their end, these leave none. Unit:
      the module 16 passed, the API-credits storefront suite 281 passed.
      `change-workflow run pre-commit --base origin/dev`: the relock and
      every repository check passed; its local `make test` stopped at the
      macOS-only bare-metal provisioning IaC suites. The fresh-context check
      found the helper's annotation too narrow for the queue's coroutine,
      fixed, and nothing else.
      *Note (pre-closeout triage, 08 F3):* outside the plan. The VM and
      bare-metal storefronts put `marketplace_signer` into the settlement
      resources they hand the mechanism registry, which no mechanism, kit or
      core code reads, as the API-credits and inference storefronts did
      before review 04 F2's fix. The entry is removed from
      `domains/vms/storefront/src/market_storefront/settlement_composition.py`,
      from both mappings in
      `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/runtime.py`,
      and from the bare-metal test helpers
      `tests/settlement_compositions.py` and `tests/test_publication_cycle.py`.
      No test is added: the entry was dead data, so no test fails before the
      fix. Unit and integration: the VM storefront suite 661 passed, the
      bare-metal storefront suite 697 passed, and `test_publication_cycle.py`
      79 passed after the last removal. `change-workflow run pre-commit
      --base origin/dev`: the relock changed nothing, `check-packaging` and
      every repository check passed; its local `make test` stopped at the
      macOS-only bare-metal provisioning IaC suites. The fresh-context check
      found the entry left in `test_publication_cycle.py`, removed, and the
      triage's document edits' wording, corrected.

## 7. Closeout

- [ ] 7.1 **Comment hygiene.** `make check-comment-hygiene` passes; the
      comments sections 3 to 5 added describe the current system and name no
      change.
      The workflow's change-names check, measured against `origin/dev`,
      reports only the `owner` fields of the four exception rows of
      `docs/development/ARCHITECTURE.toml` for `arkhai-api-selling`,
      `arkhai-api-buying`, `arkhai-api-buying-alkahest` and
      `arkhai-api-buying-arkhai-payments`. The owner accepted that report for
      this change's closeout and archive cleanup, at "Comment hygiene" and
      at every `change-workflow run pre-commit` of either (log seq 32, 11 F2:
      "i accept all of your recommendations"); any other report stops
      closeout.
- [ ] 7.2 **Import placement.** The imports sections 3 to 5 added are at
      module level, or carry their reason.
- [ ] 7.3 **Documentation compliance.** Re-check D1 to D13 against the
      placement rules, and each permanent document this change wrote for the
      current state stated declaratively and naming no change.
- [ ] 7.4 **Narrative compression.** Shorten the notes of sections 1 to 6 to
      final behaviour, validation evidence, and destinations.
- [ ] 7.5 **Roadmap currency.** The inference goal's two changes are section 6's;
      the kit goal's path is section 2's; record that no gap row closes.
- [ ] 7.6 **Campaign index currency.** This change's row and the kit goal's
      graph line; `make check-change-index`.
- [ ] 7.7 **Packaging.** `make check-packaging`, then `make
      check-architecture-change CHANGE=move-api-family-kit-into-domains`,
      which finds no row this change owns.
- [ ] 7.8 **End-to-end pipeline.** Record the run the latest passing
      validation gathered, its result on the four lanes, and that
      `e2e_credits_deal` and `e2e_inference_deal` exercise the moved family.
- [ ] 7.9 **Promotion.** Confirm what sections 2 and 6 wrote —
      `docs/guidance/repository/package-layers.md`, "Scope", the rule;
      `docs/development/ARCHITECTURE.md`, "Family kits", naming the api
      family at `domains/api`, and `openspec/specs/api-family/architecture.md`,
      "Conceptual model", describing its distributions;
      `docs/development/ROADMAP.md`'s inference goal;
      `openspec/specs/inference/architecture.md`, "Role composition over the
      family kit" — and write `openspec/specs/api-family/architecture.md`:
      "The gate", that the authority refuses a pinned key's consumption at
      another amount and that a batched item so refused is neither resent nor
      charged (D4); "Current limits", that the selling library takes the
      stage-event emitter by injection (D5); "Mechanism stages", that the
      selling library assembles the settlement composition from the resources
      a storefront passes (D7). The three `spec.md` files the deltas cover are
      the archive's. Complete the design promotion record.
- [ ] 7.10 **Guidance placement.** Read the rewritten paragraph of
      `package-layers.md` against the layer test; `make check-guidance`.
- [ ] 7.11 **Documentation citations.** `make check-doc-citations
      CHANGE=move-api-family-kit-into-domains`, then `change-workflow
      openspec validate move-api-family-kit-into-domains --strict`.
- [ ] 7.12 **Archival.** `change-workflow openspec archive
      move-api-family-kit-into-domains -y`, which merges the three deltas.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1: a family kit lives under its family's directory | `docs/guidance/repository/package-layers.md`, "Scope", the rule's home; `docs/development/ARCHITECTURE.md`, "Family kits", which names the api family at `domains/api` and states no placement rule; `openspec/specs/api-family/architecture.md`, "Conceptual model", which describes its distributions; `openspec/specs/api-family/spec.md`; `openspec/specs/market-composition/spec.md`; `openspec/specs/api-credits/spec.md` |
| D4: the authority refuses a pinned key's consumption at another amount | `openspec/specs/api-family/spec.md`, "A key is scoped to its first grant"; `openspec/specs/api-family/architecture.md`, "The gate"; `openspec/specs/api-credits/spec.md`, "Online bearer consumption" |
| D5: the selling library takes the stage-event emitter by injection | `openspec/specs/api-family/architecture.md`, "Current limits" |
| D7: the selling library assembles the settlement composition; inference composes no dispute policy | `openspec/specs/api-family/architecture.md`, "Mechanism stages"; `openspec/specs/inference/architecture.md`, "Role composition over the family kit" |
| D10: the inference goal fixes no order | `docs/development/ROADMAP.md` |
