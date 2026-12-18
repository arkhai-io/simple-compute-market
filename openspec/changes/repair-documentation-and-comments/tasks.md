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
  Done: the guide removed with `git rm`, its row removed. `make check-citations
  CHANGE=repair-documentation-and-comments` passes; the unscoped `make
  check-citations` reports none of the core agent's policy modules, and fails only on
  two lines this change did not write — `openspec/changes/README.md:663` and
  `openspec/changes/load-builds-as-inventories/proposal.md:181`, each citing the Helm
  build record that proposal plans to create, which arrived with `ecd582550` in this
  branch's base. `make check-change-index` passes. `make
  dist-policy` built `arkhai_kit_policy-0.7.4-py3-none-any.whl`, whose `python3 -m
  zipfile -l` lists no `.md` file.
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
  Done, each claim read from the code: `load_negotiation_chain` falls back to the
  entry-point group for a name absent from `_REGISTRY`; `_register_file_policy` loads
  `folder/policy.py` and registers its `middleware` callable under the folder name;
  `_discover_file_policies` scans `_default_policy_dir()` (`$XDG_CONFIG_HOME` or
  `~/.config`, then `arkhai/policies`) and `extra_policy_paths` once per process, called
  from `_load_storefront_chain` — so the page says "once, before it first resolves its
  negotiation chain" rather than "at startup". `git grep extra_policy_paths` finds no
  reader in `domains/bare_metal` or `domains/apicredits`, and in `core/buyer` and
  `domains/vms/buyer` only `[aggregation]`'s; the buyer's chain is resolved through
  `load_negotiation_chain` (`core_buyer/negotiation_client.py`), so the entry-point
  route holds for it. The buyer paragraph says a buyer scans only aggregation-policy
  directories rather than naming `[aggregation] extra_policy_paths` as the only one,
  since `core_buyer.aggregation` also scans `$XDG_CONFIG_HOME/arkhai/aggregation_policies/`.
- [x] 1.3 In `kit/policy` (D2): `pyproject.toml`'s `description` names what the kit holds
  — the negotiation middleware chain and its registry, the scalar and buyer policies,
  the listing-source guards and the negotiation thread store — and
  `_discover_file_middlewares` in `negotiation_middleware.py` keeps its body and its call
  from `load_negotiation_chain`, its docstring saying it runs once before a chain
  resolves and registers nothing, a middleware being registered by the decorator or
  found in the entry-point group. Verify: `git diff` of the module changes only the
  docstring; `make check-history-wording` passes.
  Done: the module's diff is the docstring alone; `make check-history-wording` passes.
  Correction to the task's list: the kit holds the buyer-policy interface and registry
  (`buyer_policy.py`; the concrete buyer policies are the domains'), and one
  listing-source check with its one guard (`classify_listing_source`,
  `has_matching_inventory_guard`), so the description names those, with the scalar
  middlewares, rather than "buyer policies" and "guards". The docstring also says
  policy files are the VM storefront's to discover, which is why the hook is empty.
  The section's fresh-context check found these, the two wordings of 1.2 tightened
  (the policy folders a scan skips; the decorator's module imported by "the storefront
  or the buyer"), and the change's own index row brought to the plan.
- [x] 1.4 Verification point. Unit: `kit/policy`'s suite (`make -C kit/policy test`), and
  the VM storefront's file-discovery unit tests,
  `domains/vms/storefront/tests/unit/test_file_policy_discovery.py`, which prove the
  `middleware` callable and `[negotiation] extra_policy_paths` the page now describes.
  `change-workflow run pre-commit repair-documentation-and-comments` passes.
  End-to-end: none exercises this section; the edit changes no behaviour, and none is
  owed.
  Done. Unit: `make -C kit/policy test`, 97 passed. Unit: `make -C
  domains/vms/storefront test-unit`, 1171 passed and 1 skipped; five of
  `test_file_policy_discovery.py`'s tests prove discovery from the directories handed to
  `_discover_file_policies` — each subdirectory of a listed path and the XDG default
  registered by its `middleware` callable, a file policy overriding a built-in, a broken
  policy not blocking its siblings, discovery once per process — and its other two test
  chain composition. Correction to the plan's claim: no test reads the `[negotiation]
  extra_policy_paths` setting through `negotiation_runtime._extra_policy_paths`, shows
  the scan running before the first chain resolves, or resolves a name through the
  entry-point group; those three claims of the page rest on reading the code (1.2's
  note), unchanged by this section. `change-workflow run pre-commit` passes, its `make
  validate-local` running every suite. End-to-end: none, as planned; the edits change
  no behaviour.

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
  Done: `change-workflow --version` printed `0.2.0+g55487d1`; the fixture archived its
  change as `2026-12-18-rebase-fixture` and printed "Verified all three links kept their
  intended target and fragment." The archive command keeps every link, so the depth
  links below are existing debt and no workflow-defect row is owed at closeout.
- [x] 2.2 Run the depth scan (`scm-audit-links.py`) at `HEAD` (D1, search 2) and repair
  every `archive depth candidate` it lists, each link's label, target and fragment kept
  and only its `../` depth corrected; `scm-archive-repairs.patch` holds the 138 found at
  `9cd8154b4`, and a candidate a later archive added is repaired the same way. Change
  nothing else in an archived record: a link whose target was later removed stays as it
  is (`docs/guidance/engineering/documentation.md`, "Citations resolve"). Verify: the
  scan rerun lists no `archive depth candidate`; every repaired link's fragment is a
  heading of its target, read with `change_workflow.markdown`'s anchors as the
  fixture's verification reads them; the count repaired is recorded in the task note.
  Done: the scan, run on `785b900fb`'s tree with section 1's edits uncommitted (they
  touch no archived record), listed the same 138 candidates in 17 files as at
  `9cd8154b4`, no later archive having added one, and `scm-archive-repairs.patch`
  applied as drafted. Four of its repairs, in `2026-09-13-repair-e2e-fixture-drift`
  (proposal and tasks) and `2026-11-16-spot-deals-through-arkhai-payments` (proposal
  and design), wrote `../archive/<sibling>/` in the normalized form `../<sibling>/`;
  they are written instead as `../../archive/<sibling>/`, one more `../` and nothing
  else, as this task asks. Rerun at the section's end, the scan lists no `archive depth
  candidate`. Two throwaway scripts, run under the workflow's interpreter and not kept,
  compared each archived file with `HEAD`'s: 138 links changed in 17 files, each
  gaining exactly one `../` with its fragment kept, each target existing from the file
  holding it and each fragment one of its target's `change_workflow.markdown` anchors;
  the link and line counts of every file are unchanged, and no changed line differs
  outside its link targets.
  Left for closeout's later-pass row (7.6), outside this search: two archived delta
  specs link the engineering guidance's `adversarial-design.md` at their
  permanent spec's depth, missing it from where they sit by three levels —
  `openspec/changes/archive/2026-12-02-add-buyer-account-login/specs/marketplace-identity/spec.md:200`
  and
  `openspec/changes/archive/2026-12-11-default-no-pre-settlement-capacity-hold/specs/negotiation-protocol/spec.md:5`.
  The section's fresh-context check found those, the four normalized links, and two
  overstatements in this note, corrected here.
- [x] 2.3 Verification point. No suite covers archived records; the evidence is 2.1's
  fixture result and 2.2's rerun scan and anchor check, recorded in the task notes.
  `change-workflow run pre-commit repair-documentation-and-comments` passes.
  End-to-end: none; nothing deployed reads an archived record, and none is owed.
  Done: the evidence is 2.1's and 2.2's notes; `change-workflow run pre-commit` passes,
  the archived records being inert paths, so it runs `pre-commit` alone. End-to-end:
  none, as planned.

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
  Done: the publication sentence drops the per-pool maximum, and the next says a pool
  resolving no positive maximum (override, `capacity_bounds.bare_metal` hint, or
  `[pricing].default_max_duration_seconds`, the tiers the handbook item names, linked
  to `storefront-publication`'s configuration, which holds their resolution) is not
  held, its reserved option publishing with no relative maximum and each deal bounded
  by its buyer's duration and `available_until_utc`. The test asserts no hold, an open
  listing, `max_duration_seconds is None` and accepted escrows published. The draft's
  wording was not taken. The handbook item, an upgrade note for operators of a recorded
  release, stays as it is.
- [x] 3.2 `ARCHITECTURE.md`, "Operators": state that one business deploys, operates and
  upgrades sites and storefronts together, and what follows for an operation a site does
  not offer, with no promise to revisit at a release; keep the link to
  `docs/guidance/repository/package-versions.md`'s "Before 1.0.0" and to "Compatibility
  is owed to what a release has shipped". Verify the section's links resolve (`make
  check-doc-citations`).
  Done: "currently", "not yet" and the promise to revisit at the first major release
  are gone; the passage keeps that a storefront calling an operation its site does not
  offer is unsupported with no compatibility path, states that no upgrade order is kept
  between a site and a storefront release since one business upgrades both, keeps the
  independent-party authority boundaries, and keeps both `package-versions.md` links,
  "Before 1.0.0" introduced as how packages are versioned before 1.0.0 while one
  business upgrades both — the pre-1.0 rule retained, as the owner directed. The old
  "Designs record where such ordering would matter" is kept as a property: where a
  site's write would outrun its storefront release's reader, the capability's documents
  state the effect, as `storefront-publication`'s pool constraints do, linked. The draft,
  which dropped the unsupported-operation sentence, was not taken. `make
  check-doc-citations CHANGE=repair-documentation-and-comments` passes.
- [x] 3.3 `storefront-publication/architecture.md`, the override's states: remove the account
  of the retired import record and how operators found values to re-enter, keeping that
  the override is the storefront's only per-pool tier. Check the operator handbook's
  upgrade sections ("Upgrading a deployment" and "Upgrading from marketplace 0.5.0") for
  the step an operator upgrading from a recorded release still needs (that the import
  record's values are not carried over), and add it there only if a release
  `git log --tags --no-walk` lists carried the import record and the handbook lacks it,
  saying which in the task note.
  Done: the sentence on the retired pool-keyed import record is removed; the override
  stays the storefront's only per-pool tier. No handbook step is added. The record was
  retired by `c22453bc6`, an ancestor of `marketplace-v0.3.0`, `v0.4.0` and `v0.5.0`
  and of none of the `v0.2.*` tags (`git fetch --tags`, then `git log --tags --no-walk
  --decorate` and `git merge-base --is-ancestor`), so at most the `v0.2.*` releases
  carried it. The task's literal condition holds — a tagged release carried it and the
  handbook has no re-entry step — and the judgement made against it is that none is
  owed: the handbook's "Supported databases" upgrades a pre-v0.3.0 database through
  marketplace 0.3.0 first, whose storefront reads none of the record's values (its
  tables were frozen there and are dropped from v0.4.0 by
  `20261109_002_vm_frozen_inventory_dropped`), so no upgrade from a release this
  handbook supports meets the record.
- [x] 3.4 `settlement-servicing/architecture.md`, awaiting delivery: describe the mark as a
  flag on a `pending` operation in `settlement_operations`, with the rollback rationale
  (an older release reads an ordinary pending operation and backs it off), and the
  rejected typed outcome restated as the property it explains, with no "added by
  migration" or "was rejected". Verify against `SettlementRuntime.defer_fulfillment`
  (`kit/settlement-runtime/src/market_settlement_runtime/runtime.py`) and the worker's
  post-step read.
  Done: the mark is "a flag on the `pending` operation, a column of
  `settlement_operations`, and not a state of its own"; the rollback rationale stays,
  "a release that predates it … as it always did" restated as a release that does not
  know the flag giving it the error backoff, the spec's own wording; the rejected typed outcome becomes
  the property it explains — the ready step signals the wait through
  `defer_fulfillment`'s journal write alone and returns no typed outcome, which would be
  a second signal that must agree with the released lease. Read against
  `SettlementRuntime.defer_fulfillment` (one `mark_fulfillment_awaiting_delivery`
  write) and the worker's post-step read in `servicing.py` (a pending `fulfill` with
  `awaiting_delivery` keeps its due time). This was the section's search hit at
  `settlement-servicing/architecture.md:21`, so section 4 leaves it.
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
  passed, `test_a_reserved_option_publishes_with_no_relative_maximum` among them.
  The section's fresh-context check found the dropped "designs record" property, the
  "positive" maximum, "predates the flag", and the overstatements in 3.3's and this
  note, all corrected; it also found
  `domains/bare_metal/storefront/src/arkhai_bare_metal_storefront/pool_overrides.py`'s
  `positive_lease_bound` docstring saying a pool with no positive bound "publishes
  nothing", which contradicts 3.1's corrected text and which no search of D1 finds —
  left to section 5, which edits comments, and recorded there.
  Library integration: `make -C kit/settlement-runtime test`, 320 passed, among them
  `test_servicing.py`'s awaiting-delivery tests, including
  `test_a_worker_without_the_mark_backs_off_an_awaiting_operation`, which simulates
  a reader that does not know the mark (a repository wrapper stripping
  `awaiting_delivery` from the read) for the rollback the passage states; it runs no
  older release. Both suites ran unchanged. `make check-doc-citations` and
  `change-workflow run pre-commit` pass. End-to-end: none, as planned.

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
  Done: at `af84efcc3` the search listed 47 lines, 45 of them history in 15 files
  (`buyer-orchestration` 4, `compute-delivery` 1, `deployment-state` 3, `eventing` 10
  lines in 8 passages, `frp-grant-admission` 1, `introduction-delivery` 1,
  `market-change-workflow`'s README 3, `marketplace-identity` 3, `negotiation-protocol`
  3, `physical-provisioning` 4, `registry-discovery` 2, `resource-pool-management` 2,
  `site-capacity` 5 lines in 4 passages, `storefront-publication` 2,
  `test-compatibility` 1). Restated, besides, are the same phrases where a line break
  splits them, which the line-wise grep cannot see: `eventing`'s "No routing at all
  was / rejected", `physical-provisioning`'s "Seeding only an empty registry was /
  rejected", `resource-pool-management`'s "A provider-default service setting was /
  rejected" and `site-capacity`'s "an eligibility column … was / rejected" (a
  multi-line search of the same phrases finds no other but `documentation.md`'s).
  Each states the option the system does not take with the reason it carried, as the
  owner directed ("A resume does not derive against the listing as the registry serves
  it at the resume: that would add a registry read…"); none was removed. A subagent
  drafted the restatements in this session; each was read against its paragraph here,
  and two reworded (`marketplace-identity`'s clock-advance exemption,
  `market-change-workflow`'s `--locked` sentence). The section's fresh-context check
  then found three restatements that changed meaning, all corrected:
  `buyer-orchestration`'s waivers (the `--allow-unprotected-terms` shorthand does set
  all four, so the passage says each refusal is waived on its own rather than only by
  one blanket waiver), `introduction-delivery`'s reason, which had been reversed, and
  the clock-advance exemption, narrowed to a signed administrator surface since the
  registry and the doubles advance through bearer routes; and `eventing`'s hook-row
  expiry, restated as a hook row's expiry never taking a delivery with it. It also
  found negated "which would" clauses reading backwards (`eventing`, `site-capacity`,
  `test-compatibility`, `storefront-publication`, `marketplace-identity`) and four
  ambiguous sentences (`eventing`'s routes, `negotiation-protocol`'s inventory,
  `physical-provisioning`'s startup document, `market-change-workflow`'s metrics
  source), all reworded.
  Left for closeout's later-pass row (7.6), found only by judgement and outside D1's
  phrases: `site-capacity/architecture.md`'s "Two simpler designs were considered and
  rejected" and "The alternatives each left capacity with more than one authority";
  `deployment-state/architecture.md`'s "A last-ID check, which this replaces";
  `market-change-workflow/README.md`'s account of agents' uv releases rewriting each
  other's locks; `site-capacity`'s "already close", "no longer enabled" and "the
  ledger already mixes the two"; `storefront-publication`'s "an override cannot yet
  name the hint listing"; `eventing`'s "a current limitation"; `registry-discovery`'s
  "earlier locations" and "temporary logic"; `deployment-state`'s "the unversioned
  bootstrap the storefronts once ran"; and `negotiation-protocol`'s pointer to "a known
  gap tabled in the campaign index".
- [x] 4.2 Verification point. The search rerun lists only the two hits 4.1 leaves; `git
  diff --stat` touches only companions, guidance and description documents; `make
  check-doc-citations`, `make check-guidance` and `change-workflow run pre-commit
  repair-documentation-and-comments` pass. No suite covers this prose. End-to-end: none;
  none is owed.
  Done: the rerun lists only `docs/guidance/engineering/documentation.md:54` and
  `openspec/specs/resource-pool-management/spec.md:180`; `git diff --stat` touches 14
  architecture companions and `market-change-workflow`'s README, all capability
  guidance under `openspec/specs/`, and no description document; `make
  check-doc-citations`, `make check-guidance` and `change-workflow run pre-commit`
  pass. End-to-end: none, as planned.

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
  Done: at `f1d14049a` the screen listed 214 hits; `scm-comment-history.patch` applied
  as drafted, its twenty rewrites read against their code, and the screen rerun listed
  197. Read one by one, 17 more, in 16 files, were history and are rewritten: `kit/config`'s
  `config_loader.py` (per-chain identity "after the pluggable-identity refactor") and
  `test_config_loader.py` ("previously wrote to buyer.toml"), `kit/identity`'s
  `test_identity.py` ("used to be refused"), `kit/policy`'s `scalar_policies.py`
  ("Callers used to hand these in as floats", "still spell"), `kit/site`'s `ledger.py`
  ("Generalizes the old single-dimension"), `provisioning/compute/service`'s
  `db/database.py` ("rare under the old request rates"), `test_vms_api.py` and
  `test_jobs_models.py`, `provisioning/compute`'s relay `allocator.py`, `core/registry`'s
  `test_settled_listing_vocabulary.py` and `test_validate_publish.py`,
  `domains/vms/storefront`'s `test_reconciler.py`, `test_startup_refusal.py` and
  `test_token_integration.py`, the storefront chart's `test_render.py`, and
  `e2e-tests/tests/smoke/test_storefront_smoke.py`. The screen reads Python alone; D1's
  phrases searched over other comment-bearing files found four more, rewritten:
  `domains/apicredits/service`'s packaged `settings.toml` ("No longer the gate …
  Retained only so a deployment that has not yet provisioned"), the VM role's
  `prerequisites.yml` ("TODO … disable for now"), `rescue-boot-entry.yml` ("no longer
  survives"), and `kit/alkahest`'s `oracle_cli.py` ("is the production follow-up"). Also
  rewritten, outside the searches: `domains/bare_metal/storefront`'s `pool_overrides.py`
  `positive_lease_bound` docstring, which said a pool with no positive bound "publishes
  nothing" (section 3's check found it; it publishes with no relative maximum).
  The section's fresh-context check found errors in these rewrites, all corrected:
  `settings.toml`'s first rewrite was false — the key gates every route but health and
  version through `X-Admin-Key` while the service has no signing credential or trusted
  principals (`apicredits_service/main.py`), empty leaving them open, and is never read
  with identities — and its unchanged first line was plan wording, both restated;
  `test_reconciler.py`'s docstring now says what the test proves (reported availability
  wins, a row with none falls back); the patch's `test_ledger.py` comment names the
  single-quantity claim on the mirror dimension and that secondary dimensions are
  neither checked nor held; `negotiate_cli.py` keeps "an HTTP client of the seller" and
  its resume by run-id; `prerequisites.yml`'s cause is put the right way round;
  `test_full_deal_buyer_cli.py` says sharing "would let". It also found history left in
  the blocks edited — `test_full_deal.py`'s "the timing dependence the lifecycle
  controls removed" and "The claims engine became settlement servicing …", the VM
  storefront's integration `conftest.py` "at this time" — rewritten, and restored what
  the drafts dropped: the `Makefile` and `check_doc_citations.py` again name
  `scripts/tombstones.py` and the consequence of disagreeing with the prune, and
  `alkahest.py` says it keeps no copy of the addresses.
  Left, with its reason: the VM storefront's `capacity_admin_models.py` `seller_amount`
  field description ("For now this is recorded … does not submit … yet") is a runtime
  string the API schema publishes, not a comment, so editing it changes a code token;
  it is for closeout's later-pass row (7.6).
  The 180 hits the screen still lists describe the system and stay: state transitions
  ("a listing its source no longer supports", "a lease no longer held", "can no longer
  begin"), the retired-settings contracts and their refusals (`retired_settings.py`,
  `startup_refusal.py`, `values_schema.py`, the service's `config.py`, "the old name is
  not read"), key and principal rotation ("retire the old principal", "the old key holds
  no contact"), the ledger's resize ("the old hold", "the old reservation"), "replaced
  by" naming a substitution or a double, "used to" meaning "employed to", "previously"
  ordering a test's states, and the core buyer's `profile_service.py` "the store this
  replaces", the store a write replaces.
- [x] 5.2 Give each pointer-only docstring (D1 search 4: a docstring whose whole text is
  "See …") a local summary of what the method does, returns and raises — for the
  synchronous compute provisioning client, its outcome and its timeout behaviour where
  it has one — read from the method's body and its asynchronous counterpart; and name
  the compute provisioning contract's "Explicit contract incompatibility" heading
  (`openspec/specs/compute-provisioning-contract/spec.md`) beside
  `COMPUTE_PROVISIONING_CONTRACT_VERSION` in place of the bare specification path.
  Done: `scm-comment-pointers.patch` applied as drafted, and a search of every tracked
  Python file's docstrings for one whose text or summary line is "See …" then found
  none. The draft's one-line summaries were completed by a subagent in this session and
  read here: each says what the method does, returns and raises, read from its body and
  its counterpart, and keeps its "See …" line last — 17 on
  `SyncComputeProvisioningClient`, `SyncVmOperatorClient.diagnose_host` and two on
  `SyncApiCreditListingClient`. It corrected draft claims: the pause methods'
  `at_gate` (no timer cycle still running, not whether the timer is held, which
  `paused` says), `capture_host_key` (pins the key the endpoint presents, only when it
  matches the verified fingerprint), `export_hosts` (the registry rendered as a
  document), `poll_until_complete` (`ComputeProvisioningJobError` on `failed` or
  `cancelled`, `ComputeProvisioningTimeoutError` on a read at or past the deadline that
  finds it unfinished, a success past it still returned) and `set_time` (a wall-time
  service answers 404). The section's fresh-context check found two docstrings still
  short of their code, corrected: `capture_host_key` also raises 409 with no `code` when
  the connection changes during the capture and 422 for a connection kind with no
  host-key probe, and its `host_key_pinned` also covers a concurrent pin; and
  `rotate_relay_token`'s 409 is "while the relay holds active port leases"
  (`check_relay_token_rotation`). The contract's comment names the "Explicit contract
  incompatibility" heading beside the specification's path.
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
  Done. The screens rerun: the history screen lists 180 hits, each of the kinds 5.1's
  note gives, and the pointer search finds none. A comparison of each of the 38 changed
  Python files' syntax trees with `HEAD`'s, docstrings blanked, finds no difference; the
  `Makefile`, `iac/Makefile`, `settings.toml` and two role files change comment lines
  only. `make check-history-wording`, `make check-comment-hygiene` and `make
  check-citations CHANGE=repair-documentation-and-comments` pass. Unit and integration:
  the plan's per-package list grew with the edits, to `kit/config`, `kit/identity`,
  `kit/policy`, `kit/site`, `domains/bare_metal/storefront`, `provisioning/compute` and
  the storefront chart's render tests besides; rather than each `make -C <project>
  test`, the evidence is `change-workflow run pre-commit`'s `make validate-local`, which
  runs every suite of the repository on this tree, all passing. `python3 -m py_compile`
  passes on `domains/vms/provisioning/client`'s `client.py` and the edited e2e modules
  (`test_full_deal.py`, `test_full_deal_buyer_cli.py`, the VM scenarios' `conftest.py`,
  `tests/smoke/test_storefront_smoke.py`). End-to-end: as planned, the VM lane's
  scenarios in `test_full_deal.py` and `test_full_deal_buyer_cli.py` run in every
  validation's pipeline; their docstring and comment edits change nothing they run.
  For section 6: the source of fourteen packages changed — `domains/apicredits/service`
  (its packaged `settings.toml`), `domains/apicredits/storefront`,
  `domains/bare_metal/storefront`, `domains/vms/buyer`, `domains/vms/provisioning/client`,
  `domains/vms/storefront`, `kit/alkahest`, `kit/config`, `kit/policy`, `kit/site`,
  `provisioning/compute`, `provisioning/compute/client`,
  `provisioning/compute/contracts` and `provisioning/compute/service` — more than D4
  named; 6.1 judges each against the release record.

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
  Done: after `git fetch --tags`, `git log --tags --no-walk --decorate` names
  `marketplace-v0.5.0` (`9f5eb034f`) the latest release, and its
  `manifests/release-bom.cdx.json` was read. Of the fourteen packages whose source
  sections 1 and 5 changed (5.3's note), four carry on this branch the version that
  record holds and take one patch bump: `arkhai-kit-alkahest` 0.14.2 → 0.14.3 and
  `arkhai-vms-provisioning-operator-client` 0.13.0 → 0.13.1, as planned, and, beyond the
  plan, `arkhai-kit-site` 0.15.0 → 0.15.1 (its `ledger.py` docstring) and
  `arkhai-compute-provisioning` 0.31.1 → 0.31.2 (its relay `allocator.py` docstring).
  The other ten are already past the record and take none: `arkhai-kit-policy` 0.7.4
  (recorded 0.7.3), `arkhai-kit-config` 0.6.5 (0.6.4), `arkhai-apicredits-service` 0.9.2
  (0.9.1), `arkhai-apicredits-storefront` 0.25.0 (0.24.3), `arkhai-bare-metal-storefront`
  0.34.0 (0.33.0), `arkhai-vms-buyer` 0.15.1 (0.15.0), `arkhai-vms-storefront` 0.33.0
  (0.32.1), `arkhai-compute-provisioning-client` 0.14.1 (0.14.0),
  `arkhai-compute-provisioning-contracts` 0.19.1 (0.19.0) and
  `arkhai-compute-provisioning-service` 0.31.0 (0.30.1). Every dependent bounds the
  four bumped packages from below (`git grep` over `pyproject.toml`), so no pin moves.
- [x] 6.2 Relock every project whose lock names a bumped package (`make lock
  PROJECTS="<projects>"`, uv 0.12.22 or newer; `docs/guidance/repository/locks.md`); with
  the two bumps above, the projects whose `uv.lock` names `arkhai-kit-alkahest` or
  `arkhai-vms-provisioning-operator-client` (`git grep -l` over `*uv.lock`). Relocking
  `domains/vms/buyer` and `domains/vms/storefront` needs the PyTorch CPU index.
  Done with uv 0.12.22: `make lock PROJECTS=…` over the 21 projects whose `uv.lock`
  names any of the four — `core/buyer/market-binary`, `domains/apicredits` and its
  `buyer`, `service` and `storefront`, `domains/bare_metal/buyer`,
  `domains/bare_metal/provisioning/adapter`, `domains/bare_metal/storefront`,
  `domains/compute/delivery`, `domains/vms/buyer`, `domains/vms/provisioning/adapter`
  and `client`, `domains/vms/storefront`, `e2e-tests`, `kit/alkahest`,
  `kit/fulfillment`, `kit/site`, `kit/storefront`, `provisioning/compute` and its
  `ansible` and `service` — exit 0, the PyTorch index reachable.
- [x] 6.3 Verification point. `make check-version-bumps`, `make check-locks` and `make
  check-packaging` pass; `git diff` of each lock moves only the bumped packages' versions
  and wheel names. `change-workflow run pre-commit repair-documentation-and-comments`
  passes. End-to-end: none is owed; every validation's pipeline and Helm runs build from
  these locks.
  Done: `make check-version-bumps` and `make check-locks` pass, and `make
  check-packaging` passes within `change-workflow run pre-commit`, which passes. The 21
  locks' diffs move only versions and wheel paths of the four bumped packages: 34
  `version` lines (13 alkahest, 12 site, 5 compute provisioning, 4 operator client) and
  30 wheel paths, nothing else. End-to-end: none, as planned.

## 7. Closeout

- [ ] 7.1 Comment hygiene: run `change-workflow check change-names
  repair-documentation-and-comments`, `change-workflow check task-references
  repair-documentation-and-comments`, `make check-comment-hygiene` and `make
  check-history-wording`; any report, or a comment the change rewrote that still recounts
  history, returns the change to implementation.
- [ ] 7.2 Import placement: confirm the change added or moved no import; one it did returns
  the change to implementation.
- [ ] 7.3 Documentation compliance: re-check D1–D7 against the workflow's placement rules and
  `openspec/README.md`, "Documentation placement", and confirm each permanent passage the
  change wrote describes the current state with no wording relative to the change; the
  page placement and capability-boundary questions stay with the later pass (D6).
- [ ] 7.4 Narrative compression: shorten the completed task notes to what landed, the fixture's
  version and result, the counts repaired, the release tag read and the bump verdicts,
  anything deferred, and the destinations below.
- [ ] 7.5 Roadmap currency: `docs/development/ROADMAP.md` names no goal or gap this change
  serves; record that disposition in the design-promotion record.
- [ ] 7.6 Campaign index currency: in `openspec/changes/README.md`, remove the unowned "Some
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
- [ ] 7.7 Packaging (this repository's part, `openspec/README.md`, "Packaging"): `make
  check-packaging` and `make check-architecture-change
  CHANGE=repair-documentation-and-comments` pass; the change touched none of `.agents/`,
  `.claude/` or `.codex/`, so `make check-agent-skills` is not owed.
- [ ] 7.8 End-to-end pipeline (this repository's part, `openspec/README.md`, "End-to-end
  pipeline"): record the pipeline run the latest passing validation gathered, its result,
  and the scenarios 5.3 names as exercising the change's comments; no scenario exercises
  a behaviour the change altered, since it alters none.
- [ ] 7.9 Promotion: the permanent documents are written by sections 1–5; complete the
  design-promotion record in `design.md` — D1 to the documents and comments sections 2–5
  changed; D2 to `docs/configuration.md`, "Custom policies" and "Buyer: negotiation
  policy", and `kit/policy/pyproject.toml`; D3, D4, D5 and D7 none, as the proposal says;
  D6 to `openspec/changes/README.md`'s unowned rows; roadmap and index currency as 7.5 and
  7.6 recorded. No capability gains a companion, so the capability index is unchanged.
- [ ] 7.10 Guidance placement: the change rewrote guidance passages in 4.1 and the
  description documents; read each against the layer test and run `change-workflow
  check guidance repair-documentation-and-comments`.
- [ ] 7.11 Documentation citations: `change-workflow check citations
  repair-documentation-and-comments`, `make check-citations
  CHANGE=repair-documentation-and-comments` and `make check-doc-citations
  CHANGE=repair-documentation-and-comments` pass, every unresolved citation corrected;
  the change has no spec deltas (`skip_specs: true`), which `change-workflow openspec
  validate repair-documentation-and-comments --strict` accepts.
- [ ] 7.12 Archival: `change-workflow openspec archive repair-documentation-and-comments -y
  --skip-specs`, last; correct in place any link it reports, and confirm no permanent
  `spec.md` the change touched says less than the code (its edits were to companions and
  prose only).
