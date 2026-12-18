# Tasks

Inputs prepared before planning sit in the change's `reviews` directory, which Git
ignores: draft patches (`policy-docs.patch`, `scm-archive-repairs.patch`,
`current-state.patch`, `scm-comment-history.patch`, `scm-comment-pointers.patch`), the
archive fixture (`archive-link-fixture.py`) and the scans (`scm-audit-links.py`,
`scm-audit-scan.py`). Each applied cleanly to `9cd8154b4`. A section may start from
its patch, but the patch is a draft: what the section owes is the decision it
answers to, checked against the code and the searches rerun at `HEAD`. The scripts
import the workflow's own `change_workflow` modules, so they run under the interpreter
of the installed `change-workflow`, from the repository root. None of these inputs is
committed.

## 1. Retire the kit policy guide and correct its current owner

Delivers D2: the obsolete guide leaves the `arkhai-kit-policy` wheel, its one valid
detail joins `docs/configuration.md`, the page's wrong file-discovery claims are
corrected in place, and the kit's own text says what exists. Touches
`kit/policy/src/market_policy/` (the guide and `negotiation_middleware.py`),
`kit/policy/pyproject.toml`, `docs/configuration.md` and `openspec/changes/README.md`.

- [x] 1.1 Remove `policy-making.md` from `kit/policy/src/market_policy/` (D2), and in the
  same commit remove the unowned `policy-making.md` row of `openspec/changes/README.md`
  (D6), whose citation of the guide stops resolving with it. Verify: `make
  check-citations` passes with no reference to the five absent modules, `make
  check-change-index` passes, and the wheel `make dist` builds for `arkhai-kit-policy`
  lists no `policy-making.md` (`python3 -m zipfile -l` on it).
  Done: the guide and its row removed. `make check-citations
  CHANGE=repair-documentation-and-comments` and `make check-change-index` pass; the
  unscoped check reports none of the five modules. The `arkhai-kit-policy` 0.7.4 wheel
  lists no `.md` file.
- [x] 1.2 In `docs/configuration.md`, "Custom policies" (D2): add the
  `market_policy.negotiation_middlewares` entry-point group as a registration route,
  with the `[project.entry-points."market_policy.negotiation_middlewares"]` example, and
  that `load_negotiation_chain` resolves a name not yet registered from it; state file
  discovery under `$XDG_CONFIG_HOME/arkhai/policies/` and `[negotiation]
  extra_policy_paths` as the VM storefront's, the file's callable being `middleware`,
  both there and in the seller configuration's comment on `extra_policy_paths`. In
  "Buyer: negotiation policy", say a buyer's custom middleware is registered by the
  decorator or the entry-point group, and drop the `[negotiation] extra_policy_paths`
  route no buyer reads. Leave the page where it is and every other section as it
  stands. Verify each claim against `kit/policy/src/market_policy/negotiation_middleware.py`
  (`load_negotiation_chain`), `domains/vms/negotiation/src/arkhai_vms_negotiation/storefront_round.py`
  (`_register_file_policy`, `_discover_file_policies`) and
  `domains/vms/storefront/src/market_storefront/negotiation_runtime.py`, and that
  `core/buyer` and `domains/vms/buyer` read `extra_policy_paths` only under
  `[aggregation]` (`git grep -n extra_policy_paths -- core/buyer domains/vms/buyer`).
  Done, each claim read from the code; the wording choices are `design.md`'s "Found
  during implementation".
- [x] 1.3 In `kit/policy` (D2): `pyproject.toml`'s `description` names what the kit holds
  — the negotiation middleware chain and its registry, the scalar and buyer policies,
  the listing-source guards and the negotiation thread store — and
  `_discover_file_middlewares` in `negotiation_middleware.py` keeps its body and its call
  from `load_negotiation_chain`, its docstring saying it runs once before a chain
  resolves and registers nothing, a middleware being registered by the decorator or
  found in the entry-point group. Verify: `git diff` of the module changes only the
  docstring; `make check-history-wording` passes.
  Done: the module's diff is the docstring alone; `make check-history-wording` passes.
  The description names the buyer-policy interface and registry and the one
  listing-source check and its guard, a correction to the task's list (`design.md`,
  "Found during implementation").
- [x] 1.4 Verification point. Unit: `kit/policy`'s suite (`make -C kit/policy test`), and
  the VM storefront's file-discovery unit tests,
  `domains/vms/storefront/tests/unit/test_file_policy_discovery.py`, which prove the
  `middleware` callable and `[negotiation] extra_policy_paths` the page now describes.
  `change-workflow run pre-commit repair-documentation-and-comments` passes.
  End-to-end: none exercises this section; the edit changes no behaviour, and none is
  owed.
  Done. Unit: `make -C kit/policy test`, 97 passed; `make -C domains/vms/storefront
  test-unit`, 1171 passed and 1 skipped, `test_file_policy_discovery.py` proving
  discovery by the `middleware` callable from the directories handed to the scan. The
  page's other three claims rest on reading the code (`design.md`). `change-workflow
  run pre-commit` passes. End-to-end: none, as planned.

## 2. Exercise the archive and repair the archived links

Delivers D5 and D1's archive-depth search: the current archive command's behaviour is
recorded, and every archived link written for an active change's depth names its
target again. Touches the archived records under `openspec/changes/archive/` that the
scan names, eleven changes' proposals, designs and task lists at `9cd8154b4`.

- [x] 2.1 Run the archive fixture (`archive-link-fixture.py`) (D5). It builds a disposable
  repository outside the tree, archives a change holding links to a repository guide, a
  permanent specification and an archived sibling, each with a fragment, through
  `change-workflow openspec archive`, and asserts each keeps its target and fragment.
  Record in this section's task note the `change-workflow --version` it printed and its
  result. If any link is not kept, also record the failing link, and closeout adds the
  unowned row D5 names; the repairs below proceed either way.
  Done: workflow `0.2.0+g55487d1`; the fixture printed "Verified all three links kept
  their intended target and fragment." No workflow-defect row is owed.
- [x] 2.2 Run the depth scan (`scm-audit-links.py`) at `HEAD` (D1, search 2) and repair
  every `archive depth candidate` it lists, each link's label, target and fragment kept
  and only its `../` depth corrected; `scm-archive-repairs.patch` holds the 138 found at
  `9cd8154b4`, and a candidate a later archive added is repaired the same way. Change
  nothing else in an archived record: a link whose target was later removed stays as it
  is (`docs/guidance/engineering/documentation.md`, "Citations resolve"). Verify: the
  scan rerun lists no `archive depth candidate`; every repaired link's fragment is a
  heading of its target, read with `change_workflow.markdown`'s anchors as the
  fixture's verification reads them; the count repaired is recorded in the task note.
  Done: 138 links repaired in 17 files, the same candidates as at `9cd8154b4`; the
  rerun lists none. Each repaired link gained exactly one `../`, its target existing
  and its fragment one of its target's anchors; nothing else in a record changed.
  Deferred to the later pass's unowned row: two archived delta specs linking
  `adversarial-design.md` three levels short.
- [x] 2.3 Verification point. No suite covers archived records; the evidence is 2.1's
  fixture result and 2.2's rerun scan and anchor check, recorded in the task notes.
  `change-workflow run pre-commit repair-documentation-and-comments` passes.
  End-to-end: none; nothing deployed reads an archived record, and none is owed.
  Done: `change-workflow run pre-commit` passes. End-to-end: none, as planned.

## 3. Correct the current-state passages

Delivers the proposal's third bullet, under D1's rule for restating: each passage
states the system as it stands. Touches `docs/development/DEPLOYMENT_AND_CONFIG.md`,
`docs/development/ARCHITECTURE.md`, `openspec/specs/storefront-publication/architecture.md`,
`openspec/specs/settlement-servicing/architecture.md`, and
`docs/operator-handbook.md` only where 3.3 finds an upgrade step missing.
`current-state.patch` drafts the first four.

- [x] 3.1 `DEPLOYMENT_AND_CONFIG.md`, "Bare-metal role configuration": publication no longer
  requires a maximum lease duration per pool, so the sentence states that a reserved
  option publishes with no relative maximum, a deal bounded by the duration its buyer
  names and the pool's `available_until_utc`. Verify against
  `domains/bare_metal/storefront/tests/test_http_publication_rates.py`
  (`test_a_reserved_option_publishes_with_no_relative_maximum`) and the operator
  handbook's "Bare-metal lease bounds" item.
  Done: a pool resolving no positive maximum is not held, its reserved option
  publishing with no relative maximum, each deal bounded by its buyer's duration and
  `available_until_utc`, the tiers linked to `storefront-publication`'s configuration.
  The handbook item stays.
- [x] 3.2 `ARCHITECTURE.md`, "Operators": state that one business deploys, operates and
  upgrades sites and storefronts together, and what follows for an operation a site does
  not offer, with no promise to revisit at a release; keep the link to
  `docs/guidance/repository/package-versions.md`'s "Before 1.0.0" and to "Compatibility
  is owed to what a release has shipped". Verify the section's links resolve (`make
  check-doc-citations`).
  Done: the passage states the joint upgrade, keeps the unsupported-operation sentence,
  both `package-versions.md` links and the pre-1.0 rule, and states where ordering
  would matter as a property, linking `storefront-publication`'s pool constraints.
  `make check-doc-citations CHANGE=repair-documentation-and-comments` passes.
- [x] 3.3 `storefront-publication/architecture.md`, the override's states: remove the account
  of the retired import record and how operators found values to re-enter, keeping that
  the override is the storefront's only per-pool tier. Check the operator handbook's
  upgrade sections ("Upgrading a deployment" and "Upgrading from marketplace 0.5.0") for
  the step an operator upgrading from a recorded release still needs (that the import
  record's values are not carried over), and add it there only if a release
  `git log --tags --no-walk` lists carried the import record and the handbook lacks it,
  saying which in the task note.
  Done: the sentence removed; the override stays the only per-pool tier. No handbook
  step is added: only `v0.2.*` releases carried the record, and no upgrade the
  handbook supports meets it (`design.md`, "Found during implementation").
- [x] 3.4 `settlement-servicing/architecture.md`, awaiting delivery: describe the mark as a
  flag on a `pending` operation in `settlement_operations`, with the rollback rationale
  (an older release reads an ordinary pending operation and backs it off), and the
  rejected typed outcome restated as the property it explains, with no "added by
  migration" or "was rejected". Verify against `SettlementRuntime.defer_fulfillment`
  (`kit/settlement-runtime/src/market_settlement_runtime/runtime.py`) and the worker's
  post-step read.
  Done: the mark is a flag on the `pending` operation in `settlement_operations`, with
  its rollback rationale and the typed outcome restated as the property it explains;
  read against `defer_fulfillment` and the worker's post-step read in `servicing.py`.
- [x] 3.5 Verification point. These passages describe behaviour existing tests already
  prove; run the bare-metal publication test module
  (`domains/bare_metal/storefront/tests/test_http_publication_rates.py`, application
  integration through the storefront's admin client) and the settlement-runtime kit's
  servicing tests (`kit/settlement-runtime/tests/integration/test_servicing.py`, library
  integration), unchanged, as the evidence the restated text is true. `make
  check-doc-citations` and `change-workflow run pre-commit
  repair-documentation-and-comments` pass. End-to-end: none is needed; no behaviour
  changes.
  Done. Application integration: `make -C domains/bare_metal/storefront test`, 807
  passed, the named test among them. Library integration: `make -C
  kit/settlement-runtime test`, 320 passed, among them
  `test_a_worker_without_the_mark_backs_off_an_awaiting_operation`, which simulates a
  reader that does not know the mark. `make check-doc-citations` and `change-workflow
  run pre-commit` pass. End-to-end: none, as planned.

## 4. Restate the decision history as current rationale

Delivers D1's decision-history search: every passage recording a decision states the
property the system keeps instead. Touches the companions and guidance the search
names under `openspec/specs/` and `docs/`; at `9cd8154b4` the audit's 38 lines and the
seven D1 adds (`deployment-state` two, `negotiation-protocol`, `registry-discovery`,
`site-capacity`, `storefront-publication` and `test-compatibility` companions). No draft
patch exists for this section.

- [x] 4.1 Run D1's search 1 at `HEAD`: `git grep -n -i -e 'was rejected' -e 'were rejected'
  -e 'was considered' -e 'we chose' -e 'stay rejected' -- openspec/specs docs
  AGENTS.md`. Restate each history hit as a fact about the system as it stands, keeping
  the constraint, invariant or compatibility behaviour it carried and naming an option
  the system does not take only where that explains a property it keeps
  (`docs/guidance/engineering/documentation.md`, "Provenance lives in version control");
  remove one with nothing current to say. Change no behaviour a passage states. Leave
  `resource-pool-management/spec.md`'s "an unupgraded producer whose alias were
  rejected", which describes behaviour, and `documentation.md`'s statement of the rule.
  The settlement-servicing passage is 3.4's.
  Done: 45 history lines in 15 companions, and four phrases a line break splits,
  each restated with the option the system does not take and its reason; none
  removed. How they were checked is `design.md`'s "Found during implementation".
  Deferred to the later pass's unowned row: the history wording only judgement finds,
  which the row lists.
- [x] 4.2 Verification point. The search rerun lists only the two hits 4.1 leaves; `git
  diff --stat` touches only companions, guidance and description documents; `make
  check-doc-citations`, `make check-guidance` and `change-workflow run pre-commit
  repair-documentation-and-comments` pass. No suite covers this prose. End-to-end: none;
  none is owed.
  Done: the rerun lists only `documentation.md`'s rule and `resource-pool-management`'s
  behaviour; the diff touches 14 architecture companions and `market-change-workflow`'s
  README; `make check-doc-citations`, `make check-guidance` and `change-workflow run
  pre-commit` pass. End-to-end: none, as planned.

## 5. Rewrite history comments and pointer-only docstrings

Delivers D1's history-comment and pointer-docstring searches and the proposal's fourth
bullet. Touches the files `scm-comment-history.patch` and `scm-comment-pointers.patch`
draft — among them `kit/alkahest/src/market_alkahest/alkahest.py`,
`domains/vms/buyer/src/arkhai_vms_buyer/listing_cli.py` and `negotiate_cli.py`,
`domains/vms/storefront/src/market_storefront/services/system_service.py`,
`domains/apicredits/storefront/src/apicredits_storefront/listing_publication.py`,
`domains/vms/provisioning/client/src/vm_provisioning_operator/client.py`,
`provisioning/compute/client/src/compute_provisioning_client/client.py`,
`provisioning/compute/contracts/src/compute_provisioning_contracts/contracts.py`, the
`Makefile`, `domains/vms/provisioning/iac/Makefile`, `scripts/check_doc_citations.py`,
and the test modules they name — and whatever the searches add at `HEAD`.

- [x] 5.1 Run the history-comment screen (`scm-audit-scan.py`, D1 search 3) at `HEAD`, and
  rewrite each history comment or docstring it finds, the audit's twenty included, to
  state the current invariant, constraint or compatibility behaviour, or remove it where
  nothing current remains (`docs/guidance/engineering/comments.md`, "Comments describe
  the current system"). Leave a live state transition, a compatibility contract and an
  application tombstone, which describe the system. A docstring of a test describes what
  the test proves now.
  Done: the draft's twenty, 17 more Python history comments and four in non-Python
  files rewritten, with `pool_overrides.py`'s `positive_lease_bound` docstring; the
  implementation review's finding corrected the API-credit `settings.toml` comment to
  the fallback gate's exemptions. The 180 hits left describe the system (`design.md`,
  "Found during implementation"). Deferred to the later pass's unowned row: the VM
  storefront's `seller_amount` field description, a string the API schema publishes.
- [x] 5.2 Give each pointer-only docstring (D1 search 4: a docstring whose whole text is
  "See …") a local summary of what the method does, returns and raises — for the
  synchronous compute provisioning client, its outcome and its timeout behaviour where
  it has one — read from the method's body and its asynchronous counterpart; and name
  the compute provisioning contract's "Explicit contract incompatibility" heading
  (`openspec/specs/compute-provisioning-contract/spec.md`) beside
  `COMPUTE_PROVISIONING_CONTRACT_VERSION` in place of the bare specification path.
  Done: 20 summaries — 17 on `SyncComputeProvisioningClient`,
  `SyncVmOperatorClient.diagnose_host` and two on `SyncApiCreditListingClient` — each
  saying what the method does, returns and raises, its "See …" line last; no
  pointer-only docstring remains. The contract's comment names the "Explicit contract
  incompatibility" heading.
- [x] 5.3 Verification point. The two screens rerun at `HEAD` find nothing 5.1 and 5.2 did
  not settle, each hit left saying why in the task note; `git diff` changes comments and
  docstrings only (`git diff --word-diff` shows no code token changed);
  `make check-history-wording`, `make check-comment-hygiene` and `make check-citations`
  pass; unit: each touched package's own suite collects and passes, its source and test
  modules unchanged but for comments — `kit/alkahest`, `domains/vms/buyer`,
  `domains/vms/storefront`, `domains/apicredits/storefront`, `provisioning/compute/client`,
  `provisioning/compute/contracts`, `core/registry`, `kit/capacity-publication`,
  `kit/site`, `provisioning/compute/service` and `domains/apicredits`, each by its
  `make -C <project> test`; `domains/vms/provisioning/client`, which has no suite of its
  own, and the edited e2e modules are only compiled (`python3 -m py_compile`), the VM
  adapter's and provisioning service's suites and the pipeline exercising them. `change-workflow run pre-commit
  repair-documentation-and-comments` passes. End-to-end: the VM lane's scenarios in
  `e2e-tests/tests/e2e/roles/scenarios/vms/test_full_deal.py`,
  `test_full_deal_buyer_cli.py` and their `conftest.py`, whose comments change, run in
  every validation's pipeline; nothing else is owed.
  Done. The screens rerun find nothing unsettled. The 38 changed Python files' syntax
  trees, docstrings blanked, match `HEAD`'s; the other files change comment lines only.
  `make check-history-wording`, `make check-comment-hygiene` and `make check-citations
  CHANGE=repair-documentation-and-comments` pass. Unit and integration: every suite,
  through `change-workflow run pre-commit`'s `make validate-local`, passes;
  `py_compile` passes on the operator client and the edited e2e modules. End-to-end:
  the VM lane's full-deal scenarios run in every validation's pipeline. Fourteen
  packages' source changed, for 6.1.

## 6. Bump the packages whose released bytes changed, and relock

Delivers D4. Touches the `pyproject.toml` of each package the rule picks, and the
`uv.lock` of every project naming one.

- [x] 6.1 Fetch the release tags (`git fetch --tags`), take the latest `marketplace-v*` tag
  with `git log --tags --no-walk --decorate`, and read its
  `manifests/release-bom.cdx.json` (`git show <tag>:manifests/release-bom.cdx.json`).
  For each package whose wheel contents sections 1 and 5 changed — its source,
  packaged data or metadata, not its tests — bump the patch version once if its version
  on this branch is the one that record carries, and leave it otherwise
  (`docs/guidance/repository/package-versions.md`, "A version changes when its contents
  change"; `docs/guidance/engineering/versioning.md`, "One bump per unit of work"). With
  `marketplace-v0.5.0` the latest, that is `arkhai-kit-alkahest` 0.14.2 → 0.14.3 and
  `arkhai-vms-provisioning-operator-client` 0.13.0 → 0.13.1, and `arkhai-kit-policy`
  stays at 0.7.4; if a later release recorded 0.7.4, it takes 0.7.5, and the exact pins
  on it in `kit/negotiation-runtime` and on that kit in the three storefronts move with
  their own bumps. Record the tag read and each package's verdict in the task note.
  Done: `marketplace-v0.5.0` (`9f5eb034f`) read. Bumped, at the recorded version:
  `arkhai-kit-alkahest` 0.14.2 → 0.14.3, `arkhai-vms-provisioning-operator-client`
  0.13.0 → 0.13.1, `arkhai-kit-site` 0.15.0 → 0.15.1 and `arkhai-compute-provisioning`
  0.31.1 → 0.31.2. Already past the record, not bumped: `arkhai-kit-policy` 0.7.4,
  `arkhai-kit-config` 0.6.5, `arkhai-apicredits-service` 0.9.2,
  `arkhai-apicredits-storefront` 0.25.0, `arkhai-bare-metal-storefront` 0.34.0,
  `arkhai-vms-buyer` 0.15.1, `arkhai-vms-storefront` 0.33.0,
  `arkhai-compute-provisioning-client` 0.14.1, `arkhai-compute-provisioning-contracts`
  0.19.1 and `arkhai-compute-provisioning-service` 0.31.0. No pin moves.
- [x] 6.2 Relock every project whose lock names a bumped package (`make lock
  PROJECTS="<projects>"`, uv 0.12.22 or newer; `docs/guidance/repository/locks.md`); with
  the two bumps above, the projects whose `uv.lock` names `arkhai-kit-alkahest` or
  `arkhai-vms-provisioning-operator-client` (`git grep -l` over `*uv.lock`). Relocking
  `domains/vms/buyer` and `domains/vms/storefront` needs the PyTorch CPU index.
  Done with uv 0.12.22: the 21 projects whose locks name a bumped package relocked.
- [x] 6.3 Verification point. `make check-version-bumps`, `make check-locks` and `make
  check-packaging` pass; `git diff` of each lock moves only the bumped packages' versions
  and wheel names. `change-workflow run pre-commit repair-documentation-and-comments`
  passes. End-to-end: none is owed; every validation's pipeline and Helm runs build from
  these locks.
  Done: `make check-version-bumps`, `make check-locks` and `make check-packaging`
  pass, and `change-workflow run pre-commit`; the locks move only the four packages'
  versions and wheel paths. End-to-end: none, as planned.

## 7. Closeout

- [x] 7.1 Comment hygiene: run `change-workflow check change-names
  repair-documentation-and-comments`, `change-workflow check task-references
  repair-documentation-and-comments`, `make check-comment-hygiene` and `make
  check-history-wording`; any report, or a comment the change rewrote that still recounts
  history, returns the change to implementation.
  Done: `change-workflow check change-names` and `check task-references`, `make
  check-comment-hygiene` and `make check-history-wording` each report nothing. The
  comment and docstring lines the change added, read again, state current behaviour
  and name no change, review, task or migration.
- [x] 7.2 Import placement: confirm the change added or moved no import; one it did returns
  the change to implementation.
  Done: the diff adds, removes or moves no Python import; `make check-local-imports`
  passes.
- [x] 7.3 Documentation compliance: re-check D1–D7 against the workflow's placement rules and
  `openspec/README.md`, "Documentation placement", and confirm each permanent passage the
  change wrote describes the current state with no wording relative to the change; the
  page placement and capability-boundary questions stay with the later pass (D6).
  Done: D1–D7's destinations are documents the placement table gives them, or none;
  `docs/configuration.md`'s own placement stays with the later pass. The edited
  passages state the current system, with no wording relative to the change, but for
  the history wording only judgement finds, which D1 leaves to the later pass and its
  row lists. One correction made here, in `docs/configuration.md`'s aggregation
  "Custom policies": it said "Same two paths as on the seller side", which the seller
  side's three routes, file discovery the VM storefront's alone, made untrue; it now
  says an aggregation policy is registered by the decorator or by file discovery, and
  its note names the VM storefront's policy directory.
- [x] 7.4 Narrative compression: shorten the completed task notes to what landed, the fixture's
  version and result, the counts repaired, the release tag read and the bump verdicts,
  anything deferred, and the destinations below.
  Done: sections 1–6's notes shortened to outcome, evidence, deferrals and
  destinations; the alternatives, wording choices, judgements and the fresh-context
  checks' corrections moved first to `design.md`, "Found during implementation".
- [x] 7.5 Roadmap currency: `docs/development/ROADMAP.md` names no goal or gap this change
  serves; record that disposition in the design-promotion record.
  Done: no goal or gap of the roadmap is affected; recorded in the design-promotion
  record.
- [x] 7.6 Campaign index currency: in `openspec/changes/README.md`, remove the unowned "Some
  39 sentences in the capability documents" row (D6; the `policy-making.md` row left with
  1.1); add one unowned row for the later pass, naming the testing description's offline
  review-wheelhouse procedure, the root README's Development section, the change links in
  the roadmap's completed goals, the generic change-index pointers in
  `docs/development/DEPLOYMENT_AND_CONFIG.md` and
  `docs/guidance/repository/package-layers.md`, generated-file headers (the payments kit's
  `models.py`), documentation inheritance between paired synchronous and asynchronous
  APIs, `docs/configuration.md`'s placement, and capability boundaries; add D5's
  workflow-defect row only if 2.1 recorded one; set the change's row to its closeout
  status. The row has no campaign graph line. `make check-change-index` passes.
  Done: the "Some 39 sentences" row removed, and one row added for the later pass,
  listing the items above and the ones sections 2, 4 and 5 deferred (two archived
  delta specs' links, the judgement-found history wording, the `seller_amount` field
  description); no workflow-defect row, as 2.1 found none. The change's row is `in
  closeout`. `change-workflow check index` and `make check-change-index` pass.
- [x] 7.7 Packaging (this repository's part, `openspec/README.md`, "Packaging"): `make
  check-packaging` and `make check-architecture-change
  CHANGE=repair-documentation-and-comments` pass; the change touched none of `.agents/`,
  `.claude/` or `.codex/`, so `make check-agent-skills` is not owed.
  Done: `make check-packaging` passes; `make check-architecture-change` reports the
  change owns no architecture row; `make check-agent-skills` not owed.
- [x] 7.8 End-to-end pipeline (this repository's part, `openspec/README.md`, "End-to-end
  pipeline"): record the pipeline run the latest passing validation gathered, its result,
  and the scenarios 5.3 names as exercising the change's comments; no scenario exercises
  a behaviour the change altered, since it alters none.
  Done, from validation 16 at `a489fd392`, the commit the pre-closeout review read:
  pipeline run 50350977466 succeeded — e2e-vm 1258 passed, e2e-apicredits 4 passed,
  e2e-bare-metal concluded success — with local and Helm (14 served scenarios) passing.
  The VM full-deal scenarios (`test_full_deal.py`, `test_full_deal_buyer_cli.py`, their
  `conftest.py`) ran green; they show only that the comment edits broke nothing, since
  the change alters no behaviour. The merge of `dev` after it brought only guidance and
  documentation, so the closeout commit carries `a489fd392`'s code. No `Owed by
  validation` line exists.
- [x] 7.9 Promotion: the permanent documents are written by sections 1–5; complete the
  design-promotion record in `design.md` — D1 to the documents and comments sections 2–5
  changed; D2 to `docs/configuration.md`, "Custom policies" and "Buyer: negotiation
  policy", and `kit/policy/pyproject.toml`; D3, D4, D5 and D7 none, as the proposal says;
  D6 to `openspec/changes/README.md`'s unowned rows; roadmap and index currency as 7.5 and
  7.6 recorded. No capability gains a companion, so the capability index is unchanged.
  Done: the design-promotion record completed, with heading anchors, roadmap and
  index currency among its rows. No spec deltas; the capability index is unchanged.
- [x] 7.10 Guidance placement: the change rewrote guidance passages in 4.1 and the
  description documents; read each against the layer test and run `change-workflow
  check guidance repair-documentation-and-comments`.
  Done: the change touched no guidance file — none under `docs/guidance/`, and no
  capability guidance file beside a `spec.md`; its prose edits are to companions and
  description documents, each describing the system. `change-workflow check guidance`
  and `make check-guidance` pass.
- [x] 7.11 Documentation citations: `change-workflow check citations
  repair-documentation-and-comments`, `make check-citations
  CHANGE=repair-documentation-and-comments` and `make check-doc-citations
  CHANGE=repair-documentation-and-comments` pass, every unresolved citation corrected;
  the change has no spec deltas (`skip_specs: true`), which `change-workflow openspec
  validate repair-documentation-and-comments --strict` accepts.
  Done: `change-workflow check citations`, `make check-citations` and `make
  check-doc-citations`, each scoped to the change, pass, the workflow's default
  citation check being disabled here for `make check-citations` within `make
  check-repository`; strict validation accepts the change, which has no spec deltas
  (`skip_specs: true`).
- [x] 7.12 Archival: `change-workflow openspec archive repair-documentation-and-comments -y
  --skip-specs`, last; correct in place any link it reports, and confirm no permanent
  `spec.md` the change touched says less than the code (its edits were to companions and
  prose only).
  Done: archived with `--skip-specs`, the change carrying no delta, so no permanent
  `spec.md` changed; its edits to companions and prose describe behaviour the
  specifications already require. The archive re-pointed the index's links to the
  change.
