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
      *Note:* 262 tracked files moved; nothing remains at the old path, and
      `domains/api` holds no `api` directory of its own.
- [x] 1.2 `docs/development/ARCHITECTURE.toml`: the `api` family's `directory`
      is `domains/api`. `scripts/architecture.py`: `read_path` reads a family
      only under `domains/`, as the branch this change lands on has it.
      `scripts/tests/test_architecture.py`: remove
      `test_a_family_under_kit_is_read_as_its_family` (D1). Verify: `make
      check-architecture` passes with no new exception or override row, and
      `make test-release-tooling TESTS=scripts/tests/test_architecture.py`
      passes.
      *Note:* Both files are the landing branch's bytes; `make
      check-architecture` passes with no new row.
- [x] 1.3 Move the family's `dist-api*` and `test-api*` recipes from
      `kit/Makefile` to `domains/Makefile`, with the wheelhouse variable they
      use; add them to `domains/Makefile`'s `.PHONY`, `dist-release`, and
      `test`; remove them, `test-api` from `test`, the `dist-api*` targets from
      `dist-ci`, `API_DIST_DIR`, and the comments naming them from
      `kit/Makefile` (D1). Verify: `make -C domains -n test` names `test-api`,
      `make -C kit -n test` does not, and `make dist` builds the twelve family
      wheels.
      *Note:* `kit/Makefile` is the landing branch's bytes; the recipes use
      `domains/Makefile`'s own `DIST_DIR`, the family's wheels precede API
      credits' and inference's in `dist-release`, and `make dist` builds the
      twelve.
- [x] 1.4 `.github/workflows/tests.yml`: the Node and Rust installs and the
      Rust cache's `workspaces` follow the family to the job that runs the
      domain tests, with the comment above them (D1). Verify: the conditions
      name the domain target and the cache names `domains/api/gate-ports/rust`.
      *Note:* The steps match the landing branch's shape, the cache at
      `domains/api/gate-ports/rust`; the `test-domains` job of validation 09,
      at `46541ac30`'s `tests.yml` run shows them working.
- [x] 1.5 `manifests/release-components.json`: the twelve family `path` values
      (D1). Verify: `make check-release-components` passes.
      *Note:* `make check-release-components` passes.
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
      *Note:* Exactly these seven files build the path; the six Python tests
      pass. The issue-discovery bootstrap suite was not run (design,
      "Implementation record").
- [x] 1.7 Lines inside the family that name its own path: the gate ports'
      READMEs and source comments, the TypeScript gate's `package.json`
      `repository.directory` and `homepage`, and the gate's module docstrings
      (D1). Verify: `git grep -n` finds the old path nowhere in `domains/api`.
      *Note:* Nine files; `git grep` finds the old path nowhere in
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
      *Note:* No lock changed: each records the wheelhouse by a relative path
      the move keeps. The family's, API credits' and inference's suites and
      `make check-packaging` passed; the final code's evidence is validation
      09, at `46541ac30`. `e2e_credits_deal` and `e2e_inference_deal` install
      the family's wheels from the new path; no scenario is added.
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
      *Note:* Done as written.
- [x] 2.2 `docs/development/ARCHITECTURE.md`, "Package and dependency layers"
      and "Family kits": the vocabulary paragraph and the distribution table
      name `domains/api`, and the count of distributions matches the tree; the
      domain-anatomy diagram's source and its export carry the new labels (D1).
      Verify: `git grep -n` finds the old path nowhere in `docs`.
      *Note:* The distribution table and its dependency paragraph are in
      `openspec/specs/api-family/architecture.md`, "Conceptual model", the
      split rule's trigger in `docs/guidance/repository/family-kits.md`, and
      "Family kits" names the family at `domains/api`, as the landing branch
      places one capability's package detail. The diagram's label follows the
      move; its placement is an unowned row of the kit goal.
- [x] 2.3 `docs/guidance/repository/published-packages.md`, "Published
      packages" and the npm path it names; `contract-conformance.md`;
      `migrations-at-startup.md`; `docs/development/ROADMAP.md`'s kit goal
      (D1). Verify: `make test-release-tooling
      TESTS=scripts/tests/test_publish_matrix.py` passes.
      *Note:* `test_publish_matrix.py` passes.
- [x] 2.4 The evidence sections of `openspec/specs/deployment-state/spec.md`,
      `resource-pool-management/spec.md`, and `storefront-publication/spec.md`,
      and the companions `openspec/specs/api-family/architecture.md` and
      `openspec/specs/inference/architecture.md`: each cited path (D1). The
      requirement text of `api-family`, `market-composition`, and `api-credits`
      is the archive's to write from this change's deltas. Verify: `git grep -n`
      for the old path in `openspec/specs` finds only the three requirements the deltas
      modify.
      *Note:* Nineteen citations rewritten; the seven lines in the three
      requirements the deltas modify name `domains/api` word for word as the
      deltas, on the owner's decision, so the archive's merge leaves them
      unchanged.
- [x] 2.5 The `ce88bb501^:kit/api` citations in the documents of
      `keep-buyer-credentials-private`, `derive-buyer-settlement-inputs`,
      `kit-owned-storefront-auth-and-persistence`,
      `repair-storefront-alkahest-configuration`, and
      `sign-multi-language-credits-middleware`, and in the change index (D6).
      Verify: `git grep -n` for the old path in `openspec/changes`, the archive
      left out, finds only this change's own account of the move.
      *Note:* Fourteen citations across the five changes' documents; the
      search finds only this change's own documents.
- [x] 2.6 Verification. `make check-doc-citations` reports no failure it did
      not report before the section; `make check-guidance`;
      `change-workflow run pre-commit move-api-family-kit-into-domains`.
      End-to-end: none exercises a document.
      *Note:* `make check-doc-citations` reported nothing new, and `make
      check-guidance` and the pre-commit passed. At round 1's triage (02 F1)
      the documents naming `ARCHITECTURE.md` as the placement rule's home were
      corrected to `package-layers.md`, "Scope". Nothing is owed by
      validation.

## 3. The authority refuses a pinned key's consumption at another amount

Delivers D4 and the delta requirement "A key is scoped to its first grant".
Touches `domains/api/contracts` and `domains/api/authority`.

- [x] 3.1 `arkhai_api_contracts/refusals.py`: `CHARGE_MISMATCH` beside the
      others and outside `CONSUME_REFUSALS`, whose comment says it holds the
      refusals of a key or its credit; `models.py`: the consume refusal
      model's description says the same (D4). Verify: the contracts unit suite
      and the gate's contract parity test pass unchanged.
      *Note:* The authority imports `CHARGE_MISMATCH` from the contracts, so
      the reason is declared once; the contracts and gate suites pass
      unchanged.
- [x] 3.2 `arkhai_api_authority/keys_service.py`: `consume` refuses an amount
      other than the first grant's pinned charge, after the not-found, revoked,
      and out-of-scope refusals and before the idempotency lookup and the
      balance check, answering the key's balance and debiting nothing; an
      unpinned key is charged the amount sent. `route_services.py`: the reason
      answers `409` (D4). Verify: unit cases for each scenario of the delta —
      another amount, a revoked pinned key, a replay at another amount, an
      unpinned key — and for a batch carrying one mismatched item.
      *Note:* `consume` and `consume_batch`, item by item, judge in D4's
      amended order: unknown key, out of scope, a recorded repeat as a
      duplicate, revoked, `charge_mismatch` (a pinned key's changed repeat
      included), balance. The scenarios are library-integration cases under
      "The order a consumption is judged in" in
      `tests/integration/test_keys_service.py`; the `409` mapping is a unit
      case in `tests/unit/test_route_services.py`. `test-before` showed the
      mismatch cases failing without the refusal.
- [x] 3.3 Application integration: the inference service refuses a signed
      consume of a pinned key at another amount with `409 charge_mismatch`
      through its typed client, and the API-credits service's recorded
      baselines are unchanged (D4). Verify: `make -C domains
      test-inference-service test-apicredits`.
      *Note:* The gate's typed client sees `charge_mismatch` with the
      unchanged balance, singly and in place in a batch whose other item
      applies; API credits' baselines are unchanged.
- [x] 3.4 Verification. `make -C domains test-api-authority`; the contracts
      and gate suites; `change-workflow run pre-commit
      move-api-family-kit-into-domains`.
      End-to-end: none reaches the refusal, since the gate always sends the
      pinned charge; `e2e_inference_deal` shows a pinned key still charged its
      pinned amount. None is owed.
      *Note:* The authority, contracts and gate suites and the pre-commit
      passed; validation 09, at `46541ac30` covers the merged code. No
      scenario reaches the refusal; `e2e_inference_deal` charges the pinned
      amount. None is owed.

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
      *Note:* `git grep -n "core_storefront.stage_log" --
      domains/api/selling/src` finds nothing; each storefront passes the
      emitter its server and container import, and the fixtures pass a
      `MagicMock`.
- [x] 4.2 `docs/development/ARCHITECTURE.toml`: the reason of the exception row
      for `arkhai-api-selling` on `arkhai-core-storefront` no longer lists the
      stage-event log (D5). Verify: `make check-architecture` passes.
      *Note:* The row keeps its owner; `make check-architecture` passes.
- [x] 4.3 `arkhai_api_selling/settlement_composition.py`: one builder that
      takes the contributions, stages, domain, database path, settlement
      configuration, the storefront's resources, signer, authority client,
      failure policy, worker identity, servicing interval, and event recorder,
      with an optional dispute policy and dispute interfaces, and returns the
      composition; and the stage-validation function both storefronts repeat
      (D7). The library gains no dependency. Verify: library-integration cases
      build a composition with and without a dispute policy, and assert the
      evidence service trusts only the signer passed.
      *Note:* `build_selling_settlement_composition`, with its
      library-integration cases in
      `tests/integration/test_settlement_composition.py`: resources held, not
      copied; with and without a dispute policy; evidence trusted only from
      the passed signer; a refusing stage raising before any client is built.
      The library gains no dependency.
- [x] 4.4 Each storefront's `settlement_composition.py` builds its own
      resources and calls the library's builder; API credits alone passes the
      dispute policy and the mediation interface.
      `services/fulfillment_service.py` is unchanged in both (D7). Verify:
      the storefronts' application-integration suites pass unchanged.
      *Note:* Each storefront's `settlement_resources` builds its chain
      clients, chains, Alkahest resources and probe, and calls the library's
      builder; `services/fulfillment_service.py` is unchanged in both, and
      both storefronts' suites pass.
- [x] 4.5 Verification. `make -C domains test-api-selling test-apicredits
      test-inference-storefront`; `make check-packaging`;
      `change-workflow run pre-commit move-api-family-kit-into-domains`.
      End-to-end: `e2e_credits_deal` and `e2e_inference_deal` settle and
      issue through the builder and record stage events through the injected
      emitter.
      *Note:* The selling, API-credits and inference storefront suites, `make
      check-packaging` and the pre-commit passed; validation 09, at
      `46541ac30` covers the merged code. Both deals compose through the
      builder and emit through the injected emitter; no scenario is added.

## 5. Tests take their doubles through seams, and the family replays its own pin

Delivers D8 and D9. Touches `domains/api/buying-alkahest`,
`domains/api/buying`, `domains/api/tests`, `domains/inference/buyer/tests`,
and `domains/apicredits/tests`.

- [x] 5.1 `AlkahestBuyerStage`: optional keyword collaborators for the two
      seller calls and the chain resolver its settle path uses, each resolved
      when called and falling back to the module's function (D8). Verify: the
      API-credits and inference buyer suites pass unchanged.
      *Note:* `AlkahestBuyerStage` takes `submit_settlement` and
      `wait_settlement`, each defaulting to the module's function looked up
      when called; the chain resolver planned here was dropped at round 2's
      triage (04 F1), no caller needing it. The buyer suites pass unchanged.
- [x] 5.2 The scope-refusal test moves to the Alkahest buying library's unit
      tests, driving `AlkahestBuyerStage.resume` through those collaborators
      and a settlement resume whose log, buy configuration, and seller
      principals are doubles; it replaces no library name (D8). Verify: it
      fails against the stage without the collaborators
      (`change-workflow run test-before`) and passes with them.
      *Note:* `domains/api/buying-alkahest/tests/integration/test_resume.py`,
      an integration test since it proves the resume's orchestration (04 F1):
      only the two seller calls are doubled; the chain configuration, wallet,
      registry trust and run log are the buyer's real ones from a temporary
      `buyer.toml` and state directory. `test-before` failed constructing the
      stage without the collaborators.
- [x] 5.3 `efa865c32^:domains/inference/buyer/tests/test_scope_refusal.py`: the delivered
      credential's rows are asserted by calling the settlement resume's
      `finish` with the inference contributions, a memory credential store,
      and a log double (D8). Verify: the module holds no `monkeypatch.setattr`.
      *Note:* `domains/inference/buyer/tests/test_delivered_credential.py`
      (renamed at 04 F5) calls `finish` with the inference `CONTRIBUTIONS` and
      holds no `monkeypatch.setattr`; the inference buyer's `dev` group
      declares `rich`.
- [x] 5.4 `FileCredentialStore`: optional `replace`, `fsync`, and `open`
      parameters. `tests/unit/test_credentials.py`: each standard-library
      patch becomes a parameter, the patch of a method no code under test
      calls is deleted, and the log failures use a log double or a real
      unwritable path (D8). Verify: the module patches nothing in `os` or on
      `RunLog`, and the buying unit suite passes.
      *Note:* The parameters are keyword-only, defaulting to `os.replace`,
      `os.fsync` and `os.open`, the opener reaching every open the store
      makes. The module patches nothing in `os` or on `RunLog`; the log
      failures replace the run log's file with a directory.
- [x] 5.5 The family's `tests/unit/test_issuance_pins.py` replays the
      inference-label case from the recorded fixture, its helper carrying
      accepted terms, the terms digest, and the request charge;
      `domains/apicredits/tests/test_issuance_pins.py` keeps its own cases and
      a writer for those alone. The fixture's bytes do not change (D9).
      Verify: `git diff --stat` shows no change to
      `tests/fixtures/pins/issuance_pins.json`, and both suites pass.
      *Note:* The fixture's bytes are unchanged; the family's pin module and
      the API-credits domain suite pass.
- [x] 5.6 Verification. `make -C domains test-api-buying
      test-api-buying-alkahest test-api test-inference-buyer test-apicredits`;
      `change-workflow run pre-commit move-api-family-kit-into-domains`.
      End-to-end: `e2e_credits_deal` and `e2e_inference_deal` settle through
      the Alkahest buyer stage with its default collaborators.
      *Note:* The family, inference buyer and API-credits suites and the
      pre-commit passed; validation 09, at `46541ac30` covers the merged code.
      Round 2's triage took 04 F1 to F5 (tasks 5.1 to 5.3; the unread
      `marketplace_signer` dropped from the family storefronts; two companion
      and delta phrasings). No scenario is added.

## 6. The roadmap, the notes, and the rows

Delivers D10, D12, the reason D7 states, and D4's consequence for the roadmap. Touches
`docs/development/ROADMAP.md`, `openspec/specs/inference/architecture.md`,
`openspec/changes/README.md`, and two other changes' documents.

- [x] 6.1 `docs/development/ROADMAP.md`, the inference goal: the paragraph
      fixing the campaign's order and recounting a withdrawn approach is
      replaced by its closing pointer to the change index (D10). Verify: the
      goal holds no sentence of sequence.
      *Note:* The goal's paragraph is one sentence pointing to the change
      index; nothing in it fixes a delivery order.
- [x] 6.2 `docs/development/ROADMAP.md`, the inference goal's current state:
      the sentence saying the authority's consumption route accepts a variable
      amount says instead that it charges an unpinned key the amount sent and
      refuses a key whose first grant pins a request charge, as every
      inference key's does, at any other amount, so a measured charge needs
      routes of its own (D4; the workflow's closeout part "Roadmap currency").
      Verify: the sentence agrees with the delta requirement "A key is scoped
      to its first grant". The `qualify-inference-market` row's reference to
      its goal's completion test, which D10 also names, is already corrected.
      *Note:* The sentence agrees with the delta requirement and section 3's
      code.
- [x] 6.3 `openspec/specs/inference/architecture.md`, "Role composition over
      the family kit": inference composes no dispute policy because it settles
      through Alkahest alone and reads no dispute authority (D7). Verify: the
      sentence is present and names no change.
      *Note:* Present; names no change.
- [x] 6.4 `openspec/changes/move-escrow-into-alkahest/proposal.md`: a bullet
      naming the three Alkahest buyer modules of the family's buying library,
      the VM buyer's copies, the cycle and the configuration read that keep
      them from the Alkahest kit today, and the question of a buyer-side
      Alkahest kit; and its index row's Notes (D12). Verify: the row and the
      bullet name the same three files.
      *Note:* The bullet and the row name the three files, and the VM buyer's
      own versions of the first two.
- [x] 6.5 `openspec/changes/kit-owned-storefront-auth-and-persistence/design.md`,
      "Questions to settle before planning": the negotiation service's error
      is an import of the selling library the carve-out places; and its index
      row's Notes (D12). Verify: present in both.
      *Note:* Present in both.
- [x] 6.6 Index rows' Notes: `sign-multi-language-credits-middleware` — the
      ported gates send no key scope and ignore a pinned charge, and the
      TypeScript gate answers an unknown refusal as exhausted credit;
      `keep-buyer-credentials-private` — the parameters section 5 adds to the
      credential store and the rewrite of its test module;
      `derive-buyer-settlement-inputs` — the collaborators section 5 adds to
      the Alkahest buyer stage (D12). Verify: `change-workflow check index`.
      *Note:* The gates' note also records the Rust gate, which answers an
      unknown consume refusal as exhausted credit as the TypeScript gate does,
      and that in front of the inference authority both answer every request
      as an invalid key. `change-workflow check index` passes.
- [x] 6.7 The index's unowned work for the kit goal: add the payments adapter
      the VM and bare-metal buyers each construct in near-identical lines
      (D12). The row saying the API-credit lane has never run against the
      family kit, which D12 also names, left the index with
      `compose-api-family-kit`'s archive cleanup, whose row records the run.
      Verify: `change-workflow check index`.
      *Note:* `change-workflow check index` passes.
- [x] 6.8 Verification. `make check-doc-citations
      CHANGE=move-api-family-kit-into-domains`; `change-workflow run
      pre-commit move-api-family-kit-into-domains`.
      End-to-end: none exercises a document.
      *Note:* `make check-doc-citations`, `change-workflow check index` and
      the pre-commit passed; nothing is owed by validation. Two fixes outside
      the plan landed under this section, recorded in the design's
      "Implementation record": validation 06's V1, the two API-credits
      storefront tests now waiting through `on_completion` (`tests.yml` run
      46094418018 caught it), and review 08's F3, the unread
      `marketplace_signer` removed from the VM and bare-metal storefronts and
      their test helpers.

## 7. Closeout

- [x] 7.1 **Comment hygiene.** `make check-comment-hygiene` passes; the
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
      *Note:* Run with the stale agent worktrees parked. `change-workflow
      check change-names --base origin/dev` reports exactly the four accepted
      `owner` lines (`ARCHITECTURE.toml` 287, 295, 303, 311) and nothing else;
      `change-workflow check task-references` and `make check-comment-hygiene`
      pass. The comments and docstrings sections 3 to 5 and their triages
      added describe the current system and name no change.
- [x] 7.2 **Import placement.** The imports sections 3 to 5 added are at
      module level, or carry their reason.
      *Note:* Every import sections 3 to 5 and their triages added is at
      module level. The local imports the merge brought into the API-credits
      roots are under `TYPE_CHECKING`, or carry their reason (settings resolve
      once `--config` has run), as on the landing branch.
- [x] 7.3 **Documentation compliance.** Re-check D1 to D13 against the
      placement rules, and each permanent document this change wrote for the
      current state stated declaratively and naming no change.
      *Note:* D1, D4, D5, D7 and D10 are placed as the promotion record says,
      each in a companion, the guidance's "Scope", the roadmap or a delta; D2,
      D3, D6, D8, D9, D11, D12 and D13 have no permanent destination, D12's
      hand-offs present in `move-escrow-into-alkahest`'s proposal,
      `kit-owned-storefront-auth-and-persistence`'s design and the index rows.
      `package-layers.md`, "Scope", `ARCHITECTURE.md`, "Family kits", the
      inference companion's "Role composition over the family kit" and the
      roadmap's inference goal state the current system and name no change; no
      document outside the archive and the changes cites
      `ce88bb501^:kit/api`. Corrected:
      the `arkhai-api-selling` exception row's reason named "the marketplace
      request authentication and response signing it binds", where the library
      imports `core_storefront.admission`'s roles, operations, unauthenticated
      paths and admission core; it now names those.
- [x] 7.4 **Narrative compression.** Shorten the notes of sections 1 to 6 to
      final behaviour, validation evidence, and destinations.
      *Note:* Sections 1 to 6's notes are shortened to final behaviour,
      evidence and destinations; the pass counts from before the merge give
      way to validation 09, which covers the merged code. What was worth
      keeping and not already in the design — work outside the plan, behaviour
      a caller may notice, what was not run, and what each section's
      fresh-context check fixed — is the design's "Implementation record".
- [x] 7.5 **Roadmap currency.** The inference goal's two changes are section 6's;
      the kit goal's path is section 2's; record that no gap row closes.
      *Note:* The inference goal fixes no delivery order and states the
      consumption routes' pinned-charge refusal (6.1, 6.2); the kit goal names
      the family at `domains/api` with eleven distributions (2.3). No roadmap
      gap row names this change, so none closes.
- [x] 7.6 **Campaign index currency.** This change's row and the kit goal's
      graph line; `make check-change-index`.
      *Note:* The row is `in closeout`, its Notes rewritten to the change's
      history and hand-offs with nothing left describing implementation; the
      kit goal's graph line is unchanged, since archive cleanup marks the
      change archived there and releases its dependents. `change-workflow
      check index` and `make check-change-index` pass.
- [x] 7.7 **Packaging.** `make check-packaging`, then `make
      check-architecture-change CHANGE=move-api-family-kit-into-domains`,
      which finds no row this change owns.
      *Note:* `change-workflow run pre-archive
      move-api-family-kit-into-domains`, worktrees parked, on the closeout's
      working tree over `551a37f8b`, before the archive:
      `make check-packaging` passed every packaging, layer, scope, dependency,
      kind, release-component and clock check, and `make
      check-architecture-change` found no row this change owns.
- [x] 7.8 **End-to-end pipeline.** Record the run the latest passing
      validation gathered, its result on the four lanes, and that
      `e2e_credits_deal` and `e2e_inference_deal` exercise the moved family.
      *Note:* From validation 09, at `46541ac30`, the merge of `dev` and its
      citation fix: pipeline run 47439524730 (`e2e.yml`) passed on all four
      lanes — `e2e-vm` 1140, `e2e-bare-metal` 528, `e2e-apicredits` 4,
      `e2e-inference` 1 — after a first attempt, run 47435492566, failed one
      bare-metal test on the provisioning service's keep-alive race,
      environmental and recorded as unowned work; the new attempt was on the
      owner's word (log seq 28). `e2e_credits_deal` (`test_credits_full_deal`,
      sections 1, 4 and 5) and `e2e_inference_deal`
      (`test_inference_full_deal`, sections 1, 3, 4 and 5) exercise the moved
      family and passed in both attempts. Owed by task 1.8: `tests.yml` run
      47435499395's `test · test-domains` job ran the Node and Rust installs
      and the Rust cache of `domains/api/gate-ports/rust`, and the family's
      Python suites, the TypeScript port's check and the Rust port's `cargo
      test`, each passing. Helm passed; the local kind was waived on the
      owner's word, its `test` step stopping at the Linux-only bare-metal
      provisioning IaC suite. Closeout changed no code, so the evidence
      describes the code at `551a37f8b`, whose only later commit changed
      documents.
- [x] 7.9 **Promotion.** Confirm what sections 2 and 6 wrote —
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
      *Note:* Confirmed, as 7.3 records: `package-layers.md`, "Scope", holds
      the rule; `ARCHITECTURE.md`, "Family kits", names the family at
      `domains/api`; the api-family companion's "Conceptual model" describes
      its eleven distributions; the roadmap's inference goal and the inference
      companion's "Role composition over the family kit" hold D10 and D7's
      reason. Written in `openspec/specs/api-family/architecture.md`: "The
      gate", the authority's `charge_mismatch` refusal in D4's amended order
      and what the Python gate does with a refusal it does not know, a batched
      item neither resent nor charged; "Current limits", the emitter taken by
      injection; "Mechanism stages", the settlement composition
      `build_selling_settlement_composition` assembles, each read against the
      code. The `arkhai-api-selling` exception reason, D5's other destination,
      was corrected at 7.3. The capabilities have no `index.md`. The three
      `spec.md` files are the archive's. The design promotion record below
      names every decision.
- [x] 7.10 **Guidance placement.** Read the rewritten paragraph of
      `package-layers.md` against the layer test; `make check-guidance`.
      *Note:* The rewritten paragraph of `package-layers.md`, "Scope", is
      repository guidance spanning the repository's packages, naming its
      family directories, so it belongs in `docs/guidance/repository/`; the
      companions' promoted text is description, not guidance. `make
      check-guidance` and `change-workflow check guidance` pass.
- [x] 7.11 **Documentation citations.** `make check-doc-citations
      CHANGE=move-api-family-kit-into-domains`, then `change-workflow
      openspec validate move-api-family-kit-into-domains --strict`.
      *Note:* `make check-doc-citations
      CHANGE=move-api-family-kit-into-domains` and `make check-citations ...
      CHANGE_BASE=origin/dev` pass, after one bare path in 7.3's note was
      written as a revision path; `change-workflow openspec validate
      move-api-family-kit-into-domains --strict` reports the change valid.
      `change-workflow run --base origin/dev pre-commit`, worktrees parked:
      the index, tasks, skills, spec-index, decisions, task-references and
      guidance checks, strict validation and `make check-repository` pass; the
      change-names check reports only the four accepted `owner` lines (7.1).
- [x] 7.12 **Archival.** `change-workflow openspec archive
      move-api-family-kit-into-domains -y`, which merges the three deltas.
      *Note:* Archived as
      `openspec/changes/archive/2026-12-04-move-api-family-kit-into-domains/`.
      All five delta requirements are modifications, so the merge could not
      duplicate one: `api-family`'s two and `api-credits`' "Online bearer
      consumption" were written, each once and as its delta states it;
      `api-credits`' "API credits composes the api family kit" and
      `market-composition`'s requirement already read as their deltas, their
      lines rewritten to `domains/api` at the merge of `dev`, and were left
      unchanged. The `api-family` requirement cites its companion's "Current
      limits" by plain path, as decided at review 11 (F1). The index row links
      the archive.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1: a family kit lives under its family's directory | `docs/guidance/repository/package-layers.md`, "Scope", the rule's home; `docs/development/ARCHITECTURE.md`, "Family kits", which names the api family at `domains/api` and states no placement rule; `openspec/specs/api-family/architecture.md`, "Conceptual model", which describes its distributions; `openspec/specs/api-family/spec.md`, `openspec/specs/market-composition/spec.md` and `openspec/specs/api-credits/spec.md`, written by the archive from the deltas |
| D2: the Alkahest buyer modules stay in the family's buying library | None in the permanent documents; `move-escrow-into-alkahest`'s proposal receives the three modules |
| D3: the Arkhai-payments buyer library stays as it is | None; nothing changes |
| D4: the authority refuses a pinned key's consumption at another amount, in the amended order | `openspec/specs/api-family/spec.md`, "A key is scoped to its first grant", and `openspec/specs/api-credits/spec.md`, "Online bearer consumption", each written by the archive from the deltas; `openspec/specs/api-family/architecture.md`, "The gate"; `docs/development/ROADMAP.md`, the inference goal's current state |
| D5: the selling library takes the stage-event emitter by injection | `openspec/specs/api-family/architecture.md`, "Current limits"; the `arkhai-api-selling` exception row's reason in `docs/development/ARCHITECTURE.toml` |
| D6: the move precedes the two buyer changes' closeout | None; an ordering between changes |
| D7: the selling library assembles the settlement composition; inference composes no dispute policy | `openspec/specs/api-family/architecture.md`, "Mechanism stages"; `openspec/specs/inference/architecture.md`, "Role composition over the family kit" |
| D8: two test modules take their doubles through seams | None; the tests conform to rules already written |
| D9: the family's test replays the inference-label pin | None; a test moves |
| D10: the inference goal fixes no order | `docs/development/ROADMAP.md`, the inference goal |
| D11: nothing is owed to a release | None; no compatibility is owed |
| D12: what leaves this change is named where it lands | `openspec/changes/README.md`, the rows and unowned work it names; `move-escrow-into-alkahest`'s proposal; `kit-owned-storefront-auth-and-persistence`'s design |
| D13: one change, on the branch that holds the family | None; the change's own shape |
| Roadmap currency | `docs/development/ROADMAP.md`: the inference goal (D4, D10) and the kit goal's path; no gap row closes |
| Campaign index currency | `openspec/changes/README.md`: this change's row, `in closeout` |
