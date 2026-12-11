# Implementation Tasks

*2026-12-11:* archived as delivered, in a documentation pass with no closeout review. This pass ran no suite and no lane, and no `make` target but the citation check. This change has no validation record, so no box below is ticked for a run this pass did not make; each note names the landed evidence there is. The archiving branch differs from `55795a7e0`, the commit `add-buyer-compute-rfqs`' validation 65 passed at, in nothing under `kit/`, `domains/`, `core/`, `provisioning/`, `e2e-tests/` or `helm/`.

## 1. Change the shipped defaults

- [x] 1.1 Re-verify the exposure before changing anything: no funds, escrow, or chain
      interaction gates hold placement; no rate limiting exists in the storefront; no
      per-buyer negotiation concurrency limit exists. Confirmed 2026-08-06.
- [x] 1.2 Set `capacity.hold_ttl_seconds = 0` in
      `domains/vms/storefront/src/market_storefront/settings.toml`.
- [x] 1.3 Set the same default in
      `domains/apicredits/storefront/src/apicredits_storefront/settings.toml`. The
      apicredits storefront carries the identical pattern against its quota ledger.
- [x] 1.4 Replace the comment framing 0 as a contention trade-off with the security
      justification, stating why shortening the window is not a mitigation and naming
      billing as the condition for raising it.
      *2026-12-11:* done in both files on 2026-08-06; only the VM comment stands. The API-credit comment was removed by `47a383a78` on 2026-08-12, before any release tag, and `billable-capacity-reservations` takes it (`proposal.md`, "Disposition").

## 2. Preserve coverage of the two-phase path

- [x] 2.1 Leave `storefront.bob.toml` and `storefront.credits.toml` at a non-zero value
      and annotate both with why they deliberately override the default, so a future
      reader does not align them to it.
      *2026-12-11:* four profiles carry 900 with the annotation: these two, and the lane profiles `storefront.bob.lane.toml` and `storefront.credits.lane.toml`, added since.
- [x] 2.2 Confirm a test still exercises the hold path. The one this was written
      against, `7091c186c^:domains/vms/storefront/tests/unit/test_two_phase_reserve.py`,
      which parameterized the TTL, is removed since; find what covers the path now,
      the likeliest being `domains/vms/storefront/tests/unit/test_capacity_holds.py`,
      rather than assuming.
      Confirmed by reading on 2026-12-11; this pass ran none of these tests. `test_capacity_holds.py` holds only the hold's bookkeeping round trip. The path is held by:
      - adoption at settlement, `domains/compute/delivery/tests/integration/test_drive_commit.py`: `test_a_live_hold_is_committed_and_no_second_reservation_is_placed`, `test_a_hold_commit_whose_answer_is_lost_is_retried_never_replaced`, `test_a_hold_verified_lapsed_by_its_replay_is_replaced_under_settlement`, `test_a_keyless_hold_past_its_recorded_expiry_is_replaced_under_settlement`, `test_a_refused_commit_of_a_live_hold_is_a_seller_failure`;
      - the VM storefront, `domains/vms/storefront/tests/integration/`: `test_vm_delivery_path.py::test_a_live_acceptance_hold_is_committed_and_no_second_reservation_placed`, `test_vm_multiplier.py::test_smaller_agreed_shape_reaches_the_committed_reservation` (parametrized over a duration of 900 and of 0, the successor of the removed `test_two_phase_reserve.py`), `test_negotiate_controller.py::test_force_accept_records_the_hold_and_settlement_plan`;
      - the API-credit storefront, `domains/apicredits/storefront/tests/`: `integration/test_sync_negotiation.py::test_payment_selection_places_quota_hold`, `unit/test_settlement_fulfillment.py::test_fulfillment_service_keeps_capacity_hold_until_retry_completes` and `::test_payment_refusal_releases_the_negotiations_hold_by_its_reservation`;
      - the backing gate, `kit/resource-pools-contracts/tests/unit/test_backing.py`: `test_backed_supply_places_the_hold`, `test_unbacked_supply_never_places_it`;
      - the site's side, `kit/site/tests/integration/test_ledger.py`: `test_a_reserve_retried_while_its_hold_is_held_returns_the_hold`, `test_a_reserve_retried_after_its_hold_expired_returns_the_expired_hold`, and `test_injected_time.py::test_a_hold_expires_at_the_set_instant_and_not_before`.
- [ ] 2.3 Run the VM and apicredits e2e suites and confirm the two-phase reserve path is
      still covered through the local profiles.
      Not run for this change (2026-12-11). Landed evidence: in `add-buyer-compute-rfqs`' validation 65 at `55795a7e0`, as that archived change's closeout records it, `e2e.yml` run 48566481974 concluded success on every lane, `e2e-vm` 1258 passed and `e2e-apicredits` 4 passed. The VM lane's settling seller runs at 900, and `e2e-tests/tests/e2e/roles/scenarios/vms/delivery_timing_deal.py` holds the path: stage 13a asserts exactly one reservation for the negotiation after settlement, and `Stage13d_SettlementFindsNoCapacity` releases the acceptance hold and takes the capacity, so it fails where no hold was placed. The API-credit lane runs at 900 too, but covers less: `test_credits_payment_deal.py` settles a payment deal, the one kind that holds there, and asserts nothing about the hold, and `test_credits_deal_buyer_cli.py` settles an Alkahest deal, which never holds.

## 3. Operator-facing guidance

- [x] 3.1 Correct `docs/cookbooks/vllm-apicredits-seller.md`, which instructed sellers
      to set 900.
- [x] 3.2 Search the remaining docs and quickstarts for any other guidance that enables
      pre-settlement holds.
      Searched on 2026-12-11: `docs/` (quickstarts, handbooks, cookbooks, guidance), every `README.md`, the settings files' comments, and the docstrings of the storefronts, `core/storefront`, `core/storefront-client` and `kit/site`. Nothing tells a seller to enable a hold, and nothing describes a hold as closing the window between settlement and capacity. Two things found instead: `docs/development/ARCHITECTURE.md`, "Capacity reservation", said accepted terms create a hold "where required", corrected by this pass (5.9); and the cookbook's condition for raising the value differs from the VM comment's, left as it is (`design.md`, the note under "The reasoning belongs in the settings file, not only here").

## 4. Validation

- [ ] 4.1 Run the storefront unit suites for both domains and the e2e suites. Any suite
      asserting a hold exists after acceptance under default configuration is a real
      finding, not a test to relax.
      Not run for this change (2026-12-11). Read instead: no suite asserts a hold under default configuration. Three assert there is none: `test_vm_multiplier.py::test_smaller_agreed_shape_reaches_the_committed_reservation` in its case of a duration of 0, `domains/apicredits/storefront/tests/integration/test_sync_negotiation.py::test_listed_price_accept_persists_terms_without_unfunded_hold`, and `domains/bare_metal/storefront/tests/test_http_negotiation.py::test_force_accept_records_terms_and_plan_and_reserves_nothing`. Landed evidence of the suites passing: in `add-buyer-compute-rfqs`' validation 65 at `55795a7e0`, as that archived change's closeout records it, `tests.yml` run 48563053636 had no job failing, and the pipeline run 2.3's note names concluded success on every lane.
- [x] 4.2 Confirm settlement's fresh-reserve fallback is exercised, since it is now the
      normal path rather than the exception.
      Confirmed by reading on 2026-12-11, with one limit; this pass ran none of these tests. Integration: `test_drive_commit.py::test_late_settlement_commits_the_agreement_window_on_the_first_attempt_and_every_retry`, `::test_a_lost_reserve_acknowledgement_replays_the_same_reservation`, `::test_a_settlement_placement_that_finds_no_capacity_is_a_seller_failure`, `::test_a_refused_settlement_placement_is_a_seller_failure_with_nothing_held`, and `test_vm_delivery_path.py::test_late_settlement_commits_the_agreement_window`, `::test_a_lost_reserve_acknowledgement_is_replayed_by_its_placement_key`. End to end: every bare-metal lane deal reserves at settlement with no hold, through the same delivery path, `domains/compute/delivery`, and its `BareMetalSettlementFindsNoCapacity` (`e2e-tests/tests/e2e/roles/scenarios/bare_metal/recovery_stages.py`) is the accepted residual risk itself; an API-credit Alkahest deal reserves at issuance.
      **The limit:** no lane settles a VM deal at the shipped 0. The VM lane's second seller runs at 0, but the lane settles no deal against it, and Helm validation runs no deal.
- [ ] 4.3 Run `openspec validate --all --strict` against the baseline current at
      implementation time.
      Not run over every change (2026-12-11). `change-workflow openspec validate default-no-pre-settlement-capacity-hold --strict` passed on the corrective delta before the archive, and `change-workflow openspec validate --specs --strict` passed after it (5.10, 5.11).
- [ ] 4.4 **Comment hygiene and import placement, before the pre-closeout review.** Run
      `make check-comment-hygiene` and read the comments this change added for any that
      narrate the review or migration that introduced them; move each import the change
      added to module level unless a verified circular import or a recorded lazy-load
      reason keeps it local. Closeout only confirms both. Read `_place_capacity_hold`'s
      docstring directly: it describes the hold as closing the window where the escrow
      settles but capacity is gone, which is now the accepted residual risk rather than
      a solved problem.
      Not done (2026-12-11): `make check-comment-hygiene` was not run. This change added comments in TOML files only, and no import. `_place_capacity_hold`'s docstring was rewritten when the hook moved to the kit's negotiation runtime, and neither it nor any other docstring or comment read on 2026-12-11 describes a hold as closing that window.

## 5. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in `openspec/README.md#this-repositorys-closeout-parts`.

- [ ] 5.1 **Comment hygiene — confirm.** Run `make check-comment-hygiene`, and read
      the comments this change added for any that narrate the review or migration that
      introduced them, including `_place_capacity_hold`'s docstring (4.4). Do not edit
      code here: anything to rewrite returns the change to implementation.
      Not done (2026-12-11), for the reason 4.4 gives. The VM comment was read: it says "two signed HTTP requests", where an opening accepted outright needs one, and "Turn holds back on", which narrates the change. This pass edits no settings file, so both stand.
- [ ] 5.2 **Import placement — confirm.** Check the imports this change added for any
      still local without a recorded reason; expected none, the change being
      configuration only. One that should move returns the change to implementation.
      Not needed (2026-12-11): the change added no import.
- [x] 5.3 **Documentation compliance.** Re-check this change's accepted decisions
      against `openspec/README.md`'s placement rules, and the permanent documents
      against the code they describe: `ARCHITECTURE.md` states when capacity becomes
      exclusive, and the why-shortening-fails reasoning stays in `design.md`.
      Read 2026-12-11 by the pass that archived this change, the permanent documents where they describe a hold and not in full. Found, and corrected by hand: `docs/development/ARCHITECTURE.md`, "Capacity reservation", said accepted terms create a hold "where required"; the roadmap's Goal 2 said "both storefronts place no hold before settlement", where there are three storefront programs. Found, and left for the pass that rewrites Goal 5 once its other changes are decided: Goal 5's "Value" says acquiring exclusion costs two signed requests "today", which its "Current state" contradicts; "Current state" says "both storefronts" and "before the buyer's escrow settles"; and its closing sentence settles a restored default this change does not (5.5). The detail of when capacity becomes exclusive is beside the capabilities, in `openspec/specs/compute-delivery/architecture.md` and `openspec/specs/site-capacity/architecture.md`, and the why-shortening-fails reasoning is in `design.md` and, as it bears on an operator, in `openspec/specs/storefront-publication/configuration.md`, "The acceptance hold".
- [ ] 5.4 **Narrative compression.** Compress completed-task notes to final behavior,
      material validation evidence, unresolved or deferred work, and
      permanent-documentation destinations, moving durable rationale into `design.md`
      first.
      Not needed (2026-12-11): no completed-task note existed to compress. The notes dated 2026-12-11 are this pass's.
- [ ] 5.5 **Roadmap currency.** Update the affected goal's current state and gap
      mapping in `docs/development/ROADMAP.md`, or record that no goal is affected.
      Here Goal 5's current-state description: the vector is closed by denying the
      capability, and the goal is what buys it back.
      Done in part on 2026-12-11, so not ticked: this change's row left Goal 5's gap table, a closed gap in a table of open ones, and Goal 2's sentence was corrected (5.3). Goal 5's "Current state" has stated the posture since 2026-08-06; its rewrite, with "Value" and the closing sentence, is owed by the pass that rewrites the goal once its other three changes are decided.
- [x] 5.6 **Campaign index currency.** Update this change's row, and its campaign's
      dependency graph, in `openspec/changes/README.md`, or record that both are
      unchanged. Other rows' `Depends on` are left alone: archive cleanup releases
      dependents after the closeout gate.
      Done 2026-12-11 with the archive: the row is `archived` and links the archive directory, its line left the campaign graph, and "Archived and superseded" has its paragraph. No row depended on this change, so no `Depends on` changed, and the other three Goal 5 rows were left as they are. `change-workflow check index` passed after the archive.
- [ ] 5.7 **Packaging.** Run `make check-packaging` and resolve every failure it
      reports (a failure needing a code or lock change returns the change to
      implementation).
      Not run (2026-12-11): this pass ran no packaging check, and it changes only `openspec/` and `docs/`. This change owns no architecture exception or override row.
- [ ] 5.8 **End-to-end pipeline.** Record the passing run the latest validation names,
      its result, and the scenarios that exercise this change, or an explicit blocker
      naming its cause and the change that owns it, with the validations it gates
      treated as unrun.
      Not run for this change (2026-12-11): it has no validation record. The same code ran in `add-buyer-compute-rfqs`' validation 65 at `55795a7e0`, as that archived change's closeout records it: `e2e.yml` run 48566481974 concluded success on every lane — `e2e-vm` 1258 passed, `e2e-apicredits` 4 passed, and `e2e-bare-metal` and the native Ansible gate succeeded. The scenarios that exercise this change are 2.3's and 4.2's, with 4.2's limit.
- [x] 5.9 **Promotion.** Write the permanent documents this change owes —
      `docs/development/ARCHITECTURE.md`, capacity reservation (when capacity becomes
      exclusive in a deal's lifecycle) — and complete the design-promotion record below.
      A `spec.md` the deltas cover — here `openspec/specs/negotiation-protocol/spec.md`
      — is written by the archive in 5.11, not by hand; the record names it all the
      same.
      Done 2026-12-11. `docs/development/ARCHITECTURE.md`, "Capacity reservation", owed one sentence, since the detail is beside the capabilities (5.3): accepted terms place a hold only where a storefront's operator configures one, none ships configured, and the bare-metal storefront places none. `openspec/specs/storefront-publication/configuration.md` gained "The acceptance hold": what `[capacity].hold_ttl_seconds` does, which storefronts carry it, the pool tag that caps it in the VM storefront, that the hold is unpriced and what that exposes, and the four profiles that set 900. The archive wrote the requirement (5.11), and one line of `negotiation-protocol`'s "Evidence" was added by hand for it. The record below is corrected in its note.
- [x] 5.10 **Documentation citations.** After promotion, run
      `make check-doc-citations CHANGE=default-no-pre-settlement-capacity-hold` and
      resolve every match, then
      `openspec validate default-no-pre-settlement-capacity-hold --strict`.
      Done 2026-12-11. `change-workflow openspec validate default-no-pre-settlement-capacity-hold --strict` passed on the corrective delta before the archive. After it, `python3 scripts/check_doc_citations.py`, the script that target runs, passed over every document; the workflow's `make check-citations CHANGE=default-no-pre-settlement-capacity-hold CHANGE_BASE=dev` passed; and `python3 scripts/check_guidance.py` passed over the guidance file this pass wrote in.
- [x] 5.11 **Archival.** Last, once every other part is checked: `openspec archive
      default-no-pre-settlement-capacity-hold -y` merges the deltas into
      `openspec/specs/` and moves the change under `openspec/changes/archive/`; point the
      index row at the archived directory, and run `openspec validate --specs --strict`.
      Done 2026-12-11, without `--skip-specs`. The archive added one requirement to `openspec/specs/negotiation-protocol/spec.md`, "Acceptance holds no capacity under shipped configuration", with its three scenarios, and changed nothing else under `openspec/specs/`; the diff was read. `change-workflow openspec validate --specs --strict` passed, 31 of 31.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| Uncompensated pre-settlement holds are not a shipped default; the setting documents its exposure and the condition for enabling it | `openspec/specs/negotiation-protocol/spec.md` — "Unfunded exclusivity is not a shipped default" |
| When capacity becomes exclusive in a deal's lifecycle | `docs/development/ARCHITECTURE.md`, capacity reservation |
| The security justification an operator reads before raising the value | `domains/vms/storefront/src/market_storefront/settings.toml` and the apicredits equivalent |
| Why shortening the hold window is not a mitigation, and why the paid-buyer race is the smaller risk | This change's `design.md` |
| Roadmap currency (5.5) | `docs/development/ROADMAP.md`: no gap row for this change in Goal 5, and Goal 2's sentence on holds |
| Campaign index currency (5.6) | `openspec/changes/README.md`: its row, the campaign graph, and "Archived and superseded" |

*2026-12-11:* three rows above moved. The first row's requirement is `negotiation-protocol`'s "Acceptance holds no capacity under shipped configuration", written by the corrective delta the archive merged, not "Unfunded exclusivity is not a shipped default"; that the setting documents its exposure is no part of it, and the key, its exposure and what bounds it are described in `openspec/specs/storefront-publication/configuration.md`, "The acceptance hold". The second row's text in `docs/development/ARCHITECTURE.md`, "Capacity reservation", is one sentence, and the detail is in `openspec/specs/compute-delivery/architecture.md` and `openspec/specs/site-capacity/architecture.md`. The third row holds for the VM `settings.toml` alone: the API-credit comment was removed by `47a383a78` and passes to `billable-capacity-reservations`.

Archived 2026-12-11 as delivered, in a documentation pass outside the workflow's closeout steps, with no closeout review. That pass:

- replaced the ADDED delta with one corrective ADDED delta, which the archive merged (5.11; `proposal.md`, "Disposition");
- recorded what was delivered, what was lost and what passes to `billable-capacity-reservations`, and where this change's documents do not hold (`proposal.md`, "Disposition"; the notes dated 2026-12-11 in `design.md`);
- confirmed by reading which tests and lane stages hold the hold path and settlement's reserve with no hold (2.2, 2.3, 4.1, 4.2), and searched the documents for guidance that enables a hold (3.2);
- corrected by hand one sentence of `docs/development/ARCHITECTURE.md` and one of the roadmap's Goal 2, removed this change's row from Goal 5's gap table, and described the key in `openspec/specs/storefront-publication/configuration.md` (5.3, 5.5, 5.9);
- set the index row to `archived`, dropped its line from the campaign graph, and added its paragraph under "Archived and superseded" (5.6).

It ran no suite, no lane and no `make` target but the citation check, and edited no code and no settings file. 2.3, 4.1, 4.3, 4.4, 5.1, 5.2, 5.4, 5.5, 5.7 and 5.8 stay unchecked, each saying why. The one limit of the landed evidence is 4.2's: no lane settles a VM deal at the shipped 0.
