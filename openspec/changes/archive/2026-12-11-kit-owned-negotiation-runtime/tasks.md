# Implementation Tasks

## 1. Compare before moving

- [x] 1.1 Re-verified: VM had 1,324 lines, API credits had 652, and bare metal had no runtime.
      Noted 2026-12-11: bare metal had a negotiation service of its own, round zero
      only, which this change left in place. `bare-metal-mock-provisioned-deal`
      (archived 2026-10-09) deleted it and composed bare metal onto the kit runtime.
- [x] 1.2 Recorded the control-flow and domain-edge drift in `design.md`.
- [x] 1.3 Kept protocol guards/state transitions in kit and moved codecs, price
      references, resource/quota/key validation, agreement terms, artifacts,
      persistence, and holds behind domain hooks.

## 2. Extract onto the seam

- [x] 2.1 Extracted the mechanism into `kit/negotiation-runtime`.
- [x] 2.2 The kit imports only identity and policy foundation contracts; concrete
      storefront/domain/configuration behavior is injected.
      Noted 2026-12-11: the kit also depends on `arkhai-injected-time` now, for its
      clock. It still imports no storefront and no domain.
- [x] 2.3 Recorded each drift disposition and its rationale in `design.md`.

## 3. Compose every domain

- [x] 3.1 Composed every existing VM and API-credit production caller onto the kit
      runtime and exposed the same resolver/hook contract to the bare-metal
      composition track, which had no caller in this checkout.
      Noted 2026-12-11: bare metal's own negotiation service was the caller left
      uncomposed (1.1). All three storefronts build the kit runtime today.
- [x] 3.2 Deleted the VM, API-credit, and interim core lifecycle modules rather than
      retaining aliases or compatibility imports.
- [x] 3.3 Supplied schema-opaque opening/continuation resolvers and domain hook
      interfaces for bare metal to consume without importing another domain.

## 4. Packaging follow-through

- [x] 4.1 Added the kit's and the root's build, CI/PyPI matrix, storefront dependency/reinit, Docker
      wheel-refresh, and distribution-package coverage.
      Noted 2026-12-11: the CI and PyPI matrix entries and the Docker wheel-refresh
      lines no longer exist; later packaging changes replaced them. The kit's build and
      test targets are in `kit/Makefile`, the wheel is listed in
      `manifests/release-components.json` and
      `docs/guidance/repository/published-packages.md`, and the distribution coverage is
      `test_migrated_storefront_wheels_require_negotiation_runtime` in
      `domains/apicredits/tests/test_distribution.py`.
- [x] 4.2 Regenerated the kit lock and updated both storefront locks for the new wheel.
      Noted 2026-12-11: three storefronts pin the wheel now, bare metal's with them.

## 5. Validation

- [ ] 5.1 Run the kit, VM, API-credit, bare-metal, and conformance suites. Disclose
      any suite not run.
      Not run for this change (2026-12-11): it has no validation record, and this pass
      ran no suite. Landed evidence: marketplace 0.3.0 and 0.4.0 carry the kit and all
      three storefronts' compositions onto it (the trees tagged `marketplace-v0.3.0` and
      `marketplace-v0.4.0`). The same code was run by `add-buyer-compute-rfqs`'
      validation 65 at `55795a7e0`, whose record names `tests.yml` run 48563053636 with
      no job failing
      (`openspec/changes/archive/2026-12-10-add-buyer-compute-rfqs/tasks.md`, its task
      12.8); that workflow's jobs include the kit suites and the VM, bare-metal and
      API-credit domain suites, in which each domain runs core's conformance suite
      (`market_core.domain_conformance`). Nothing under `kit/negotiation-runtime` or in
      the three storefronts' `negotiation_runtime.py` has changed since that commit.
- [x] 5.2 Removed every VM/API-credit/core lifecycle implementation and legacy import.
- [ ] 5.3 Validate behavior against the recorded drift matrix, per concern, not against
      a general impression that the suites pass.
      Not done as a recorded step (2026-12-11), and this pass ran no suite. Read on
      2026-12-11: each guard `design.md`'s "Drift disposition" makes universal has a
      unit test in `kit/negotiation-runtime/tests/unit` — the authenticated actor at an
      opening (`test_opening_actor_mismatch_fails_before_resolution_or_policy`), the
      canonical principals at a continuation
      (`test_continuation_principal_mismatch_fails_before_policy_and_effects`), the
      recorded listing
      (`test_recorded_binding_mismatch_fails_before_acceptance_effects`), terminal-state
      rejection (`test_administrative_acceptance_refuses_a_terminal_negotiation`), and
      success recorded only after the agreement
      (`test_a_buyer_accept_records_success_after_its_agreement`). The behaviour of the
      deleted modules was not compared with the kit's.
- [ ] 5.4 Run `openspec validate --all --strict`.
      Run 2026-12-11 as `change-workflow openspec validate --all --strict`: 84 items
      pass and 21 fail. This change, `market-composition` and `negotiation-protocol`
      pass. The 21 failures are other open changes that carry no delta. Left unticked:
      the whole run does not pass. `change-workflow openspec validate
      kit-owned-negotiation-runtime --strict` passes, noting that the archive would
      refuse this change's delta because a requirement of its title exists (6.12).

## 6. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in `openspec/README.md#this-repositorys-closeout-parts`.

Listed in an earlier order; closeout works the parts in the order of `arkhai-change-workflow`'s guidance, "Closeout".

- [ ] 6.1 **Comment hygiene — confirm.** Run `make check-comment-hygiene`, and read
      the comments this change added for any that narrate the review or migration that
      introduced them, including the kit modules' docstrings for references to the
      domain they were moved from. Do not edit code here: anything to rewrite returns
      the change to implementation.
      Not run (2026-12-11): this pass ran no check of the code. Read on 2026-12-11: the
      kit's docstrings and comments name no domain and no history. Left in the code and
      not fixed here, `kit-owned-storefront-shell`'s: the kit answers `no_floor_price`
      by matching a domain's error message; the VM and API-credit adapters import
      `stage_event` inside functions; and the name of the
      deleted `sync_negotiation` module survives in a docstring of
      `arkhai_vms_negotiation/rl/torch_arkhai_strategy.py` and in test file names.
      `proposal.md`'s "Disposition" names each.
- [x] 6.2 Kit imports are foundation-only; domain imports remain in composition adapters.
- [x] 6.3 Promoted the ownership and recovery requirements to
      `openspec/specs/market-composition/spec.md`.
      Archival uses `--skip-specs`: this task synchronized the specification by hand.
      Noted 2026-12-11: the text written by hand was not the delta's, and
      `bare-metal-mock-provisioned-deal` has since modified the requirement, "Kit-owned
      synchronous negotiation runtime", to its present text.
- [x] 6.4 Compressed closeout notes to the final mechanism/hook split, drift
      disposition, and package surfaces.
- [x] 6.5 Updated Goal 4's current state and removed the completed negotiation-copy gap.
- [x] 6.6 Completed the design-promotion record and permanent architecture/testing docs.
      Noted 2026-12-11: the record below was completed on that date with where the
      architecture and testing text is now.
- [x] 6.7 **Campaign index currency.** Update this change's row, and its campaign's
      dependency graph, in `openspec/changes/README.md`, or record that both are
      unchanged. Other rows' `Depends on` are left alone: archive cleanup releases
      dependents after the closeout gate.
      Done 2026-12-11 with the archive: the row is `archived` and links the archive
      directory, the campaign diagram says `(archived)`, and "Archived and superseded"
      has its paragraph. No archive cleanup follows this pass, so it also removed the
      change from the `Depends on` of the two rows that listed it,
      `kit-owned-storefront-shell` and `bare-metal-and-credits-domain-stacks`, whose
      statuses are unchanged, and recorded in the first's row and proposal the three
      leftovers it takes. `change-workflow check index` passed.
- [x] 6.8 **Documentation citations.** After promotion, run
      `make check-doc-citations CHANGE=kit-owned-negotiation-runtime` and resolve every
      match, then `openspec validate kit-owned-negotiation-runtime --strict`.
      Done 2026-12-11. `python3 scripts/check_doc_citations.py
      kit-owned-negotiation-runtime`, the script that target runs, passed before and
      after the archive, as did the same script over the whole repository after it.
      `change-workflow openspec validate kit-owned-negotiation-runtime --strict` passed
      before the archive (5.4). The workflow's own check, `change-workflow check
      citations kit-owned-negotiation-runtime --base origin/dev`, passed before the
      archive and afterwards reports one citation, none of this change's: the index row
      of `kit-owned-storefront-shell`, which 6.7 edited, already named
      `kit/storefront-contracts`, a package `kit-owned-storefront-auth-and-persistence`
      plans and no branch has.
- [ ] 6.9 **End-to-end pipeline.** Record the passing run the latest validation names,
      its result, and the scenarios that exercise this change, or an explicit blocker
      naming its cause and the change that owns it, with the validations it gates
      treated as unrun.
      Not run for this change (2026-12-11): it has no validation record. The same code
      was run by `add-buyer-compute-rfqs`' validation 65 at `55795a7e0`: `e2e.yml` run
      48566481974, success on every lane, `e2e-vm` 1258 passed, `e2e-apicredits` 4
      passed, and `e2e-bare-metal` succeeded (its task 12.8; 5.1 above says how that
      commit relates to the code today). Every deal in the three lanes negotiates
      through the kit runtime.
- [ ] 6.10 **Packaging.** Run `make check-packaging` and resolve every failure it
      reports (a failure needing a code or lock change returns the change to
      implementation).
      Not run (2026-12-11). The documentation pass that archived this change changed
      only documents, so a packaging run would report on the branch, not on this
      change. The packaging this change added has since been replaced (4.1).
- [x] 6.11 **Documentation compliance.** Re-check this change's accepted decisions
      against `openspec/README.md`'s placement rules, and the permanent documents
      against the code they describe.
      Done 2026-12-11, by reading. The requirement "Kit-owned synchronous negotiation
      runtime" was read against the kit runtime and says nothing false of it. Three
      sentences beside it, written by later changes, did, and were corrected by hand:
      `openspec/specs/market-composition/architecture.md`, "Negotiation runtime
      composition", said API credits contributes no listing-source check, and it
      contributes one; `docs/development/ARCHITECTURE.md`, "Discovery and negotiation",
      said the kit runtime resolves a listing's domain from its recorded binding, where
      the storefront's injected resolver does, and API credits' reads no binding; and
      the roadmap's Goal 4 named VM and API credits alone as injecting hooks, where bare
      metal does too. The roadmap's paragraph "Design promotion (2026-08-15)" and its
      gap row on how a continuation is resolved were left as they are.
      `python3 scripts/check_guidance.py` passed.
- [x] 6.12 **Archival.** Last, once every other part is checked: `openspec archive
      kit-owned-negotiation-runtime -y --skip-specs` moves the change under
      `openspec/changes/archive/` without re-applying the deltas 6.3 synchronized by
      hand; point the index row at the archived directory, and run
      `openspec validate --specs --strict`.
      Done 2026-12-11, as `change-workflow openspec archive
      kit-owned-negotiation-runtime -y --skip-specs`, with 6.1, 6.9 and 6.10 unchecked,
      and for a reason beside the one above: `bare-metal-mock-provisioned-deal`
      modified the requirement 6.3 wrote by hand, and the archive refuses an ADDED
      requirement whose title exists. The archive changed nothing under
      `openspec/specs/`, the index row links the archived directory, and
      `change-workflow openspec validate --specs --strict` passed, 31 of 31.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| Kit-owned synchronous negotiation runtime | `openspec/specs/market-composition/spec.md`, "Kit-owned synchronous negotiation runtime" |
| Where the existing implementations diverged and which behavior was chosen | This change's `design.md` |
| What the kit owns and what a domain injects | `openspec/specs/market-composition/architecture.md`, "Negotiation runtime composition"; `docs/development/ARCHITECTURE.md`, "Kit areas" and "Discovery and negotiation" |
| Protocol invariants are tested once, in the kit | `openspec/specs/negotiation-protocol/testing.md` |
| Goal 4's current state | `docs/development/ROADMAP.md`, "Goal 4 — Make a domain a composition of kit" |

The last three rows were added on 2026-12-11. The change wrote that text on 2026-08-15
in `docs/development/ARCHITECTURE.md`, `docs/development/TESTING.md` and the roadmap;
the rows name where it is today.

Archived 2026-12-11 as delivered, in a documentation pass and outside the workflow's
closeout steps, with no closeout review, and with `--skip-specs`: the one delta, an
ADDED "Kit-owned synchronous negotiation runtime", is left unmerged, because the
permanent requirement of that title already says what it says. The change was
implemented on 2026-08-15, before the workflow kept a log, reviews, or validation
records, and has none. 5.1, 5.3, 5.4, 6.1, 6.9 and 6.10 stay unchecked: none was run
for this change, or, for 5.4, the run did not pass whole. The notes beside them say
what landed evidence shows.
