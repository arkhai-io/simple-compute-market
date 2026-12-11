# Implementation Tasks

*2026-12-11:* archived as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review. The tasks below are as written in August 2026. A note dated 2026-12-11 says what is true of a task today, and what evidence stands behind it, wherever its text or its box would mislead. The paragraph that closes section 6 states the archive's form.

## 1. Define the seam

- [x] 1.1 Re-verify `design.md`'s Context measurements before designing against them:
      the eight concerns, their per-domain line counts, and that bare metal still has
      none of them.
- [x] 1.2 Define where kit-owned storefront runtime sits, what a domain supplies to it,
      and its composition point, extending the injected-contract shape
      `storefront-domain-parameterization` establishes.
- [x] 1.3 Confirm the dependency direction: kit depends downward only, per
      "From-below kit dependencies". The concerns being moved currently import freely
      from their domains, so check rather than assume.
      *2026-12-11:* `kit/storefront` imports no domain package and no deployed service. Under the layer and scope rules in force since 2026-10-13 it carries two divergences `docs/development/ARCHITECTURE.toml` records, neither owned by this change: its dependency on `core/storefront` (owner `kit-owned-storefront-auth-and-persistence`) and its dependency on `kit/alkahest` (owner `move-escrow-into-alkahest`).

## 2. Extract `alkahest_service`

- [x] 2.1 Compare the VM and API-credits implementations line by line and record where
      they already differ. `design.md` names silent drift resolution as the way a
      refactor becomes a behavior change.
- [x] 2.2 Move the mechanism into kit; leave chain configuration domain-supplied.
- [x] 2.3 Compose all three domains, including bare metal, which has no implementation
      today. Remove both existing copies in this change.
      *2026-12-11:* all three compose the kit's construction, today through its per-chain constructor handed to the Alkahest chain probe (`proposal.md`, "Disposition (2026-12-11)"), and no storefront has an `alkahest_service` module. One hand-built construction remains outside the two copies this task removed: the VM storefront's `escrow show` command (`domains/vms/storefront/src/market_storefront/groups/escrow.py:384-399`), which predates the extraction. It is noted on `move-escrow-into-alkahest`.
- [x] 2.4 Focused tests: kit unit coverage; each domain's chain client construction
      behaves identically to before; bare metal gains the concern.
      *2026-12-11:* the tests that hold this today: the kit's, for the factory and the per-chain constructor (`kit/storefront/tests/unit/test_alkahest_clients.py:32`, `:67`, `:95`, `:126`, `:137`), and bare metal's composition of its client from a configured Alkahest section (`domains/bare_metal/storefront/tests/test_app_composition.py:745`).

## 3. Extract `negotiation_watchdog`

- [x] 3.1 Compare the two implementations and record differences, as in 2.1.
- [x] 3.2 Move the sweep mechanism into kit; leave the timeout value and terminal-state
      vocabulary domain-supplied.
- [x] 3.3 Compose all three domains and remove both copies.
      *2026-12-11:* all three call the kit's sweep from a step held by the kit's loop controller (`proposal.md`, "Disposition (2026-12-11)"), and no storefront has a `negotiation_watchdog` module.
- [x] 3.4 Focused tests: stale threads are marked abandoned on the same schedule as
      before, per domain; bare metal gains the sweep.
      *2026-12-11:* "the same schedule as before" does not hold for API credits, by design: its hard-coded 15-second cadence became its configured interval, 60 seconds by default (`design.md`, "Implementation and drift record (2026-08-15)"). The tests that hold the sweep and each schedule today: the kit's (`kit/storefront/tests/unit/test_negotiation_watchdog.py:66`, `:107`, `:128`), VM's (`domains/vms/storefront/tests/unit/test_negotiation_watchdog.py:88`, `:107`, `:126`, `:148`, `:176`), API credits' (`domains/apicredits/storefront/tests/unit/test_server_composition.py:104`), and bare metal's (`domains/bare_metal/storefront/tests/test_app_composition.py:564`).

## 4. Packaging follow-through

- [x] 4.1 Update build targets and Dockerfile wheel-refresh entries for the kit package
      gaining modules and the domain wheels losing them.
      *2026-12-11:* done, then superseded: no Dockerfile names the kit's wheel today, and each storefront depends on the published distribution by exact version, `arkhai-kit-storefront==0.13.1` (`domains/vms/storefront/pyproject.toml:35`, `domains/apicredits/storefront/pyproject.toml:23`, `domains/bare_metal/storefront/pyproject.toml:39`).
- [x] 4.2 Regenerate affected lockfiles and verify they contain no absolute paths — this
      repository has been bitten by stale and machine-specific lock entries before.

## 5. Validation

*2026-12-11:* this pass ran no suite. Each task below says what was run and what landed evidence stands in for what was not; a box is checked only where the pass ran what the task names. The archiving branch changes nothing outside `openspec/` and `docs/` since `57bfb49bd`. The change landed on 2026-08-15 (`d858d8ac6`), and every marketplace release tag, `marketplace-v0.2.0` through `marketplace-v0.4.0`, contains it.

- [ ] 5.1 Run the kit suites, all three domains' storefront suites, and the domain
      conformance suite. Disclose any suite not run.
      Not run by this pass (2026-12-11), and no run was recorded for this change when it landed. Landed evidence: `tests.yml` run 48777354078 at `57bfb49bd`, success in all 34 jobs, among them `test · test-kits`, `test · domains-test-storefront`, `test · domains-test-bare-metal`, `test · domains-test-apicredits`, `test · domains-test-vms-domain`, and `test · test-core`.
- [x] 5.2 Confirm no domain retains a local implementation of either extracted concern —
      the property that makes the extraction complete rather than additive.
      *2026-12-11:* holds for both concerns: no storefront has a module of either name. The one hand-built chain client is the VM storefront's `escrow show` command (2.3).
- [x] 5.3 Run `openspec validate --all --strict` against the baseline current at
      implementation time.
      Run 2026-12-11, against the tree as this pass leaves it rather than the one of 2026-08-15. `change-workflow openspec validate --all --strict`, before the archive: 83 passed, 21 failed, this change among the passed; the 21 are other active changes, 20 with no delta and `add-persistent-buyer-profiles` with MODIFIED requirements that omit scenarios their base has. After the archive, with this change and two others archived that day no longer counted: 80 passed, and the same 21 failed. `change-workflow openspec validate --specs --strict`: 31 of 31, before the archive and after it. `change-workflow openspec validate kit-storefront-composition-seam --strict`: valid, with no warning that the archive would refuse a delta; against the original delta it warned that the archive would refuse it, the title "Cross-cutting storefront runtime is kit-owned" being already present.
- [ ] 5.4 **Comment hygiene and import placement, before the pre-closeout review.** Run
      `make check-comment-hygiene` and read the comments this change added for any that
      narrate the review or migration that introduced them; move each import the change
      added to module level unless a verified circular import or a recorded lazy-load
      reason keeps it local. Closeout only confirms both. Read the moved modules'
      docstrings; they describe a domain-local concern.
      Not checked (2026-12-11): half was run. `python3 scripts/check_comment_hygiene.py`, the script `make check-comment-hygiene` runs, which reads the tree and writes nothing, passed. The moved modules' docstrings were read and describe kit mechanisms (`kit/storefront/src/market_storefront_kit/negotiation_watchdog.py:1`, `alkahest_clients.py:1`). The comments the change added inside the three storefronts were not read line by line. Import placement is 6.2's note: two function-level imports the change added stand.

## 6. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in `openspec/README.md#this-repositorys-closeout-parts`.

Listed in an earlier order; closeout works the parts in the order of `arkhai-change-workflow`'s guidance, "Closeout".

- [ ] 6.1 **Comment hygiene — confirm.** Run `make check-comment-hygiene`, and read
      the comments this change added for any that narrate the review or migration that
      introduced them, including the moved modules' docstrings (5.4). Do not edit code
      here: anything to rewrite returns the change to implementation.
      Not checked (2026-12-11): half was run, as 5.4 says. The script passed and the three kit modules' comments and docstrings were read; the comments the change added inside the storefronts were not.
- [x] 6.2 **Import placement.** Central rather than incidental here: extraction changes
      import direction, and a function-level import retained to dodge a cycle would hide
      a layering violation.
      *Correction recorded 2026-12-11:* checked in August with no evidence recorded, and two function-level imports the change added stand. Neither hides a cycle: one imports the standard library, the other the Alkahest SDK and `kit/alkahest`, which does not import `kit/storefront`. `kit/storefront/src/market_storefront_kit/composition.py:125` imports `asynccontextmanager` from the standard library inside a function, with no recorded reason; it is noted on `kit-owned-storefront-shell`, which rewrites that assembly. `alkahest_clients.py:39-44` loads the Alkahest SDK and the address-configuration helpers inside `_load_dependencies`; a policy with a missing requirement then fails before the SDK is imported, which `kit/storefront/tests/unit/test_alkahest_clients.py:137` holds for the eager factory, and no comment records that as the reason. It is noted on `move-escrow-into-alkahest`, which moves the factory into `kit/alkahest`. This pass edits no code.
- [x] 6.3 **Documentation compliance.** Confirm the kit-ownership and no-copy-survives
      rules landed in `market-composition`, the seam's shape in
      `market-composition/architecture.md`, and that `ARCHITECTURE.md` describes what
      the storefront role composes rather than implements.
- [x] 6.4 **Narrative compression.** Compress completed-task notes to final behavior,
      validation evidence, and promotion destinations; keep the per-concern drift
      comparisons, which later extractions will want.
- [x] 6.5 **Roadmap currency.** Update Goal 4's current-state description and gap
      mapping in `docs/development/ROADMAP.md`.
      *2026-12-11:* the Goal 4 text this task wrote had gone stale in three statements of its first "Current state" paragraph: that the kit owns container construction, which each domain's build hook does; that a domain contributes middleware, which the composition does not take; and that only VM and API credits contribute routes and timing while bare metal composes the two concerns, where all three do both. They are corrected in the same pass, and the paragraph "Design promotion (2026-08-15)", a dated record in a document that holds current state, is deleted: this change is the last of the three it names to be archived.
- [x] 6.6 **Promotion.** Complete the design-promotion record below.
      Archival uses `--skip-specs`: this task synchronized the specification by hand.
      *Correction recorded 2026-12-11:* what this task wrote to `openspec/specs/market-composition/spec.md` was both requirements under the delta's titles, in other words (`design.md`, "Disposition of the original delta requirements"). The archive does not use `--skip-specs`: it merges the corrective delta that replaced the original. Two sentences this task wrote to the companion's "Storefront composition kit" had gone stale and are corrected by hand in the same pass.
- [x] 6.7 **Campaign index currency.** Update this change's row, and its campaign's
      dependency graph, in `openspec/changes/README.md`, or record that both are
      unchanged. Other rows' `Depends on` are left alone: archive cleanup releases
      dependents after the closeout gate.
      Done 2026-12-11 with the archive: the row is `archived` and links the archive directory, every node of the campaign diagram's first block says `(archived)`, and "Archived and superseded" has its paragraph. Unlike the task's text, one other row's `Depends on` was changed: the change was removed from `kit-owned-storefront-shell`'s, since the index check refuses a dependency on an archived change and no archive cleanup follows this pass. That change stays `in design`. The other change that depended on this one, `bare-metal-and-credits-domain-stacks`, was archived the same day by its own pass. `change-workflow check index` passed.
- [x] 6.8 **Documentation citations.** After promotion, run
      `make check-doc-citations CHANGE=kit-storefront-composition-seam` and resolve every
      match, then `openspec validate kit-storefront-composition-seam --strict`.
      Done 2026-12-11. `python3 scripts/check_doc_citations.py kit-storefront-composition-seam`, the script that target runs, passed before and after the archive, and `change-workflow openspec validate kit-storefront-composition-seam --strict` passed before it (5.3).
- [ ] 6.9 **End-to-end pipeline.** Record the passing run the latest validation names,
      its result, and the scenarios that exercise this change, or an explicit blocker
      naming its cause and the change that owns it, with the validations it gates
      treated as unrun.
      Not run for this change (2026-12-11): it has no validation record. The same code ran in `add-buyer-compute-rfqs`' validation 65 at `55795a7e0`: `e2e.yml` run 48566481974, success on every lane (`openspec/changes/archive/2026-12-10-add-buyer-compute-rfqs/tasks.md`, its task 12.8). `57bfb49bd` differs from that commit outside `openspec/` and `docs/` only in a skill, the root `Makefile`, two release scripts, and one script's test. Every lane starts its storefront through the kit composition. No lane scenario steps the negotiation watchdog, whose evidence is the unit tests 3.4 names.
- [ ] 6.10 **Packaging.** Run `make check-packaging` and resolve every failure it
      reports (a failure needing a code or lock change returns the change to
      implementation).
      Not run (2026-12-11). Landed evidence for one of its checks: the job `check · architecture` succeeded in `tests.yml` run 48777354078 at `57bfb49bd`. The four scripts `make check-architecture-change` runs, `python3 scripts/check_architecture_{layers,scope,dependencies,kinds}.py --change kit-storefront-composition-seam`, which read the tree and write nothing, passed: this change owns no exception or override row. The pass that archived this change changed only `openspec/` and `docs/`.
- [x] 6.11 **Archival.** Last, once every other part is checked: `openspec archive
      kit-storefront-composition-seam -y --skip-specs` moves the change under
      `openspec/changes/archive/` without merging the deltas, which 6.6 synchronized by
      hand; point the index row at the archived directory, and run
      `openspec validate --specs --strict`.
      *2026-12-11:* superseded on one point: archive without `--skip-specs`, so the corrective delta merges (6.6's correction).
      Done 2026-12-11, without `--skip-specs`. The archive modified one requirement of `openspec/specs/market-composition/spec.md`, "Cross-cutting storefront runtime is kit-owned", and nothing else under `openspec/specs/`; the diff was read: the body's "a kit, or in its family's kit where it speaks one market family's vocabulary," for "the storefront kit", its added "the admission core its routes admit through,", and the WHEN of the scenario "A new domain composes a storefront", with the body's lines re-wrapped and no other word changed. `change-workflow openspec validate --specs --strict` passed, 31 of 31.

Archived 2026-12-11 as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review. That pass:

- replaced the two original delta requirements with one corrective delta, a modification of "Cross-cutting storefront runtime is kit-owned", which the archive merged (6.11; `design.md`, "Disposition of the original delta requirements");
- corrected by hand the permanent passages this change wrote that had gone stale: two sentences of the companion's "Storefront composition kit" (6.6) and three statements of the roadmap's Goal 4, whose "Design promotion (2026-08-15)" paragraph it deleted (6.5);
- set the index row to `archived`, added its paragraph under "Archived and superseded", and released the one open change that depended on this one, `kit-owned-storefront-shell` (6.7);
- noted the five leftovers on the open changes that own them: the kit's unused watchdog loop, its unused eager chain factory, and one function-level import on `kit-owned-storefront-shell`, and the VM storefront's hand-built chain client in `escrow show` and the factory's unexplained lazy SDK load on `move-escrow-into-alkahest` (`proposal.md`, "Disposition (2026-12-11)").

It ran no suite and no `make check-packaging`, and did not read the comments the change added inside the three storefronts. 5.1, 5.4, 6.1, 6.9, and 6.10 stay unchecked for those reasons, each saying which.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| Cross-cutting storefront runtime is kit-owned and composed; kit depends downward only | `openspec/specs/market-composition/spec.md` — "Cross-cutting storefront runtime is kit-owned" |
| An extracted concern leaves no domain-local implementation, and a domain lacking it gains it | `openspec/specs/market-composition/spec.md` — "An extracted concern leaves no domain-local implementation" |
| The seam's shape: kit owns mechanism, the domain supplies codecs and configuration | `openspec/specs/market-composition/architecture.md` |
| What the storefront role composes rather than implements | `docs/development/ARCHITECTURE.md` |
| Why the smallest concerns go first, and how drift between copies is resolved | This change's `design.md` |
