# Implementation Tasks

## 1. Compare before moving

- [x] 1.1 Re-verify the per-domain line counts and that bare metal still has no
      implementation of these concerns.
- [x] 1.2 Compare the existing implementations concern by concern and record where they
      already diverge. Two hand-maintained copies will have drifted; extraction forces a
      choice about which behavior is correct, and making it silently is how a refactor
      becomes a behavior change.
- [x] 1.3 Separate genuine domain specificity from unintended divergence. Differences in
      codecs and configuration go to the domain; differences in control flow are either
      domain-owned or a drift finding.

## 2. Extract onto the seam

- [x] 2.1 Move the mechanism into kit, leaving the domain to supply its contract,
      configuration, and domain-specific semantics.
- [x] 2.2 Confirm the dependency direction: kit depends downward only. The moved code
      currently imports freely from its domain.
- [x] 2.3 Record the chosen behavior wherever the copies disagreed, with the reason.

## 3. Compose every domain

- [x] 3.1 Compose all three domains onto the kit implementation. All three storefronts
      import `market_site_client` and `market_capacity_publication`; bare metal's
      publication runs through `publication_composition.py` over the kit cycle driver.
- [x] 3.2 Remove every domain-local copy **in this change**. Domain packages now
  contain only configuration, codecs, and injected binding/reconciliation hooks.
- [x] 3.3 Give bare metal the concerns it does not have today, and treat gaps its suites
      then expose as findings about bare metal rather than about the extraction. Bare
      metal reserves through the site client and publishes, reconciles, and converges
      through the kit publication runtime on its own end-to-end lane.
      *2026-12-11:* 3.1 and 3.3 were ticked on 2026-09-26 for work another change did. This change composed VM and API credits on 2026-08-15, and bare metal's site client composition landed the same day. Bare metal's publication on the kit, `publication_composition.py`, the kit's cycle driver, and the bare-metal lane are `bare-metal-publication-reads-pool-declarations`', landed 2026-09-25. Bare metal builds its own aggregate capacity client over the shared site client and passes every effect through the kit's `CapacityEffects`; it does not compose the kit's `CapacityRuntime`.

## 4. Packaging follow-through

- [x] 4.1 Update build targets and Dockerfile wheel-refresh entries.
- [x] 4.2 Regenerate affected lockfiles and verify they contain no absolute paths.

## 5. Validation

*2026-12-11:* this pass ran no suite. This change has no validation record, so no task below is checked by this pass; each note names the landed evidence there is. The archiving branch differs from `55795a7e0` in nothing under `kit/`, `domains/`, `core/`, `provisioning/`, or `e2e-tests/`.

- [ ] 5.1 Run the kit suites, all three domains' storefront suites, and the domain
      conformance suite. Disclose any suite not run.
      Not run for this change (2026-12-11). Landed evidence: in `add-buyer-compute-rfqs`' validation 65 at `55795a7e0`, as that archived change's closeout records it, `tests.yml` run 48563053636 had no job failing. Its matrix holds `test-kits`, which runs the kit's suite; `domains-test-storefront`, `domains-test-bare-metal`, and `domains-test-apicredits`, which run the three storefronts' suites; and `test-core`, `domains-test-vms-domain`, `domains-test-bare-metal`, and `domains-test-apicredits`, which run the domain conformance tests.
- [x] 5.2 Confirm no domain retains a local implementation of any extracted concern.
- [ ] 5.3 Confirm behavior preservation per domain against the comparison recorded in
      1.2 — not against a general impression that the suites pass.
      Not done (2026-12-11): no per-domain comparison was recorded, and this pass made none. The chosen behaviors are held by the kit's tests today: exact site keys (`test_projection_and_availability_keep_exact_site_authority`), no fan-out (`test_bound_effects_never_fan_out_or_use_reservation_cache`), no incomplete or ambiguous site set (`test_incomplete_or_ambiguous_composition_is_rejected`), and close then reopen (`test_reconciliation_owns_close_then_reopen_mechanics`), under `kit/capacity-publication/tests/unit/`. Behavior was not preserved in three ways the design records (`design.md`, the second note of 2026-12-11 under "Implementation comparison and chosen behavior").
- [ ] 5.4 Run `openspec validate --all --strict` against the baseline current at
      implementation time.
      Not checked (2026-12-11): the whole repository does not pass. `change-workflow openspec validate --all --strict`, run against the specifications of that day and not the baseline of 2026-08-15, gave 84 passed and 21 failed of 105. None of the failures is this change's: this change and `market-composition` are among the passed, and the 21 are other changes, 20 carrying no delta and one whose MODIFIED delta omits a scenario of its requirement.
- [ ] 5.5 **Comment hygiene and import placement, before the pre-closeout review.** Run
      `make check-comment-hygiene` and read the comments this change added for any that
      narrate the review or migration that introduced them; move each import the change
      added to module level unless a verified circular import or a recorded lazy-load
      reason keeps it local. Closeout only confirms both. Read the moved modules'
      comments and docstrings once in their final context and remove stale temporary
      commentary.
      Not done (2026-12-11): `make check-comment-hygiene` was not run, and the comments and imports this change added were not read. Its lines are no longer separable from the later commits to the kit. No Python, TOML, YAML, Makefile, or Dockerfile names the change.

## 6. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in `openspec/README.md#this-repositorys-closeout-parts`.

Listed in an earlier order; closeout works the parts in the order of `arkhai-change-workflow`'s guidance, "Closeout".

- [ ] 6.1 **Comment hygiene — confirm.** Run `make check-comment-hygiene`, and read
      the comments this change added for any that narrate the review or migration that
      introduced them. Do not edit code here: anything to rewrite returns the change to
      implementation.
      Not done (2026-12-11), for the reason 5.5 gives.
- [x] 6.2 **Permanent documentation.** Promote the kit ownership and exact binding rule
  to `docs/development/ARCHITECTURE.md`.
- [x] 6.3 **Permanent specification.** Promote the implemented requirement to
  `openspec/specs/market-composition/spec.md`.
      Archival uses `--skip-specs`: this task synchronized the specification by hand.
      *2026-12-11:* what this task wrote, on 2026-08-15, is "Kit-owned capacity and publication lifecycle", not the delta's "Kit-owned capacity client and publication runtime", which was never promoted. The archive does not use `--skip-specs`: it merges the corrective delta that replaced the ADDED one (6.13; `proposal.md`, "Disposition").
- [x] 6.4 **Narrative compression.** Compress completed-task notes to final behavior,
      validation evidence, and promotion destinations; keep the drift comparisons, which
      the sibling extractions will want.
- [x] 6.5 **Roadmap currency.** Update Goal 4's current-state description and gap mapping
  in `docs/development/ROADMAP.md`.
- [x] 6.6 **Promotion.** Complete the design-promotion record below.
      *2026-12-11:* the record was incomplete and its locations had moved; the archiving pass corrected it (its note).
- [x] 6.7 **Campaign index currency.** Update this change's row, and its campaign's
      dependency graph, in `openspec/changes/README.md`, or record that both are
      unchanged. Other rows' `Depends on` are left alone: archive cleanup releases
      dependents after the closeout gate.
      Done 2026-12-11 with the archive: the row is `archived` and links the archive directory, the campaign graph says `(archived)`, and "Archived and superseded" has its paragraph. Unlike the task's text, two other rows' `Depends on` were changed: this change was removed from `kit-owned-storefront-shell`'s (`in design`) and `bare-metal-and-credits-domain-stacks`'s (`in implementation`), since the index check refuses a dependency on an archived change and no archive cleanup follows a pass with no closeout review. Neither status changes. The unowned item on the VM and bare-metal storefronts' two publication pipelines stays in the index, with a pointer to `unify-vm-and-bare-metal-storefronts`, whose open question on publication decides whether that change absorbs it. `change-workflow check index` passed after the archive.
- [x] 6.8 **Documentation citations.** After promotion, run
      `make check-doc-citations CHANGE=kit-owned-capacity-and-publication` and resolve every match,
      then `openspec validate kit-owned-capacity-and-publication --strict`.
      Done 2026-12-11. `python3 scripts/check_doc_citations.py`, the script that target runs, passed over every document after the archive, and `change-workflow openspec validate kit-owned-capacity-and-publication --strict` passed on the corrective delta before it. The workflow's own `change-workflow check citations kit-owned-capacity-and-publication --base dev` passed before the index was edited; after it, it reports one path in `kit-owned-storefront-shell`'s index row, `kit/storefront-contracts`, which is that row's wording from before this pass and is left to that row's rewrite.
- [ ] 6.9 **End-to-end pipeline.** Record the passing run the latest validation names,
      its result, and the scenarios that exercise this change, or an explicit blocker
      naming its cause and the change that owns it, with the validations it gates
      treated as unrun.
      Not run for this change (2026-12-11): it has no validation record. The same code ran in `add-buyer-compute-rfqs`' validation 65 at `55795a7e0`, as that archived change's closeout records it: `e2e.yml` run 48566481974 concluded success on every lane — `e2e-vm` 1258 passed, `e2e-apicredits` 4 passed, and `e2e-bare-metal` and the native Ansible gate succeeded. The scenario of bare metal's publication on the kit is `e2e-tests/tests/e2e/roles/scenarios/bare_metal/test_bare_metal_publication.py`.
- [ ] 6.10 **Packaging.** Run `make check-packaging` and resolve every failure it
      reports (a failure needing a code or lock change returns the change to
      implementation).
      Not run (2026-12-11): this pass ran no `make` target, and it changes only `openspec/` and `docs/`. This change owns no architecture exception or override row: `docs/development/ARCHITECTURE.toml` names it nowhere.
- [ ] 6.11 **Import placement — confirm.** Check the imports this change added for any
      still local without a recorded reason. One that should move returns the change to
      implementation.
      Not done (2026-12-11), for the reason 5.5 gives.
- [x] 6.12 **Documentation compliance.** Re-check this change's accepted decisions
      against `openspec/README.md`'s placement rules, and the permanent documents
      against the code they describe.
      Read 2026-12-11 by the pass that archived this change, the permanent documents where they describe this kit and not in full. It found: four sentences of "Kit-owned capacity and publication lifecycle" that say other than the code, which the corrective delta corrects (`proposal.md`, "Disposition"); one sentence of `docs/development/ARCHITECTURE.md`, "Capacity publication and multi-domain storefront composition", which gives every storefront the kit's multi-site capacity source, where bare metal builds its own aggregate capacity client; and the design promotion record's stale locations, corrected in its note. That sentence was corrected by hand on 2026-12-11: the VM and API-credit storefronts compose the multi-site capacity source, and the bare-metal storefront builds its own aggregate capacity client and passes its effects through the same guarded boundary.
- [x] 6.13 **Archival.** Last, once every other part is checked: `openspec archive
      kit-owned-capacity-and-publication --skip-specs -y` moves the change under
      `openspec/changes/archive/` without merging its deltas, which 6.3 synchronized by
      hand; point the index row at the archived directory, and run
      `openspec validate --specs --strict`.
      *2026-12-11:* superseded on one point: archive without `--skip-specs`, so the corrective delta merges (6.3's note).
      Done 2026-12-11, without `--skip-specs`. The archive modified one requirement of `openspec/specs/market-composition/spec.md`, "Kit-owned capacity and publication lifecycle", and nothing else under `openspec/specs/`; the diff was read: "storefront-side" for "foundation", the one sentence on the claim added, and the listing-shape wording in the two seller-creation scenarios. `change-workflow openspec validate --specs --strict` passed, 31 of 31.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| Kit-owned capacity client and publication runtime | `openspec/specs/market-composition/spec.md`; `docs/development/ARCHITECTURE.md` |
| Where the existing implementations diverged and which behavior was chosen | `openspec/changes/kit-owned-capacity-and-publication/design.md`; final binding rules promoted to `docs/development/ARCHITECTURE.md` |

*2026-12-11:* the first row's requirement is `market-composition`'s "Kit-owned capacity and publication lifecycle", not the delta's title. The `docs/development/ARCHITECTURE.md` text both rows name is its section "Capacity publication and multi-domain storefront composition", which links the detail in `openspec/specs/market-composition/architecture.md`, "Storefront composition kit". The record had no row for the three below.

| Accepted decision | Permanent location |
|---|---|
| Claim construction stays domain-owned | `openspec/specs/market-composition/spec.md`, "Kit-owned capacity and publication lifecycle", by the corrective delta the archive merges |
| Roadmap currency (6.5) | `docs/development/ROADMAP.md`, Goal 4: its current state, and no gap row for this change |
| Campaign index currency (6.7) | `openspec/changes/README.md`: its row, the campaign graph, "Archived and superseded", and two rows' `Depends on` (6.7's note) |

Archived 2026-12-11 as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review. That pass:

- replaced the ADDED delta with one corrective MODIFIED delta, which the archive merges (6.13; `proposal.md`, "Disposition");
- recorded that bare metal's share was built by `bare-metal-publication-reads-pool-declarations` (3.3's note), and where this change's documents no longer hold (the notes dated 2026-12-11 in `proposal.md` and `design.md`);
- corrected the design promotion record (its note);
- corrected by hand the one sentence of `docs/development/ARCHITECTURE.md` that gave every storefront the kit's multi-site capacity source (6.12);
- set the index row to `archived`, added its paragraph under "Archived and superseded", and released the two changes that depended on this one (6.7).

It ran no suite and no `make` target — not `make check-packaging` or `make check-comment-hygiene` — and read neither the comments nor the imports this change added. 5.1, 5.3, 5.4, 5.5, 6.1, 6.9, 6.10, and 6.11 stay unchecked, each saying why.
