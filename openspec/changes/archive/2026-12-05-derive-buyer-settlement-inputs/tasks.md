# Implementation Tasks

One implementation section, then closeout. Decisions are cited as `D<n>` from
`design.md`; requirements by the delta that states them (`buyer-orchestration`,
`api-family`). The end-to-end scenario is run by validation, not on the
implementing machine.

**Dependencies.** `compose-api-family-kit`, whose buyer-side Alkahest stage this
changes, and `keep-buyer-credentials-private`, on whose branch it is stacked.

## 1. Derived Alkahest inputs and no override flags

Touches `domains/api/buying-alkahest/src/arkhai_api_buying_alkahest/` (`stage.py`,
`chains.py`), `domains/api/buying/src/arkhai_api_buying/` (`buy.py`, `stages.py`),
`domains/api/buying-arkhai-payments/src/arkhai_api_buying_arkhai_payments/stage.py`,
their tests, `domains/apicredits/buyer/tests/`,
`e2e-tests/tests/e2e/roles/scenarios/apicredits/test_credits_deal_buyer_cli.py`,
and `docs/cookbooks/vllm-apicredits-seller.md`.

- [x] 1.1 Empty `AlkahestBuyerStage.options`; read the wallet with no
      overrides, the token and decimals from the selected escrow, and the
      escrow identity from the run (D1, D2, D4, D5). Drop `select_chain_for_listing`'s
      override and point its refusals at the listing and configuration (D3).
      *Done.* `options` is `()`; `wallet()` takes no overrides; the
      negotiation's decimals come from `token_decimals`, which refuses a
      native-token escrow or an unreadable token; settle reads the chain from
      the accepted proposal or run log and the escrow from `deal.escrow_uid`.
      `select_chain_for_listing` has no override and no all-chains fallback,
      and every refusal names the listing.
- [x] 1.2 `buy`: choose the chain per listing in the session's proposal step,
      build the escrow adapters from the accepted proposal's chain at
      settlement, and scale explicit prices after selection through
      `BuySession.scale_explicit_prices(initial, maximum, matches)`, refusing
      tokens of different decimals (D3, D4; `api-family` "A buyer stage adds no
      mechanism override to a normal command"). The payments session takes the
      new signature.
      *Done.* The session keeps the configured chains, chooses one in
      `propose`, and builds its escrow adapters from the accepted proposal's
      chain in `settle`; buy's `run_started` no longer records a chain, since
      none is chosen before discovery. `buy.py` scales after
      `select_settlement_for_matches`.
- [x] 1.3 Tests: the Alkahest library's session tests (no options, per-listing
      chain, `--yes` refusal naming candidates, scaling from the selected
      token, mixed decimals refused); the plugin's `test_negotiate_cli.py`
      (prices scaled from the chain's decimals, removed flags refused) and
      `test_settle_credentials.py` (wallet and chain from configuration and
      run); the buying library's selection tests for the new call order.
      *Done.* Alkahest library (`test_buy_session.py`): no options,
      one-chain selection, skip, `--yes` refusal naming both chains, scaling
      from the selected token, mixed decimals and native token refused,
      adapters on the accepted chain. Plugin (`test_negotiate_cli.py`): the
      negotiation's prices scaled by the chain's decimals, `negotiate --yes`
      refusing a two-chain listing by name, every removed flag refused on
      `buy`, `negotiate`, and `settle` (18 cases), and `buy` scaling explicit
      prices from the selected listing's token. That last ordering is a
      property of the `buy` command, so it is proven there, through the
      plugin app with discovery and `run_buy` replaced, rather than by a
      buying-library unit test. `test_settle_credentials.py` asserts settle's
      chain, escrow, and address come from the run and configuration.
- [x] 1.4 Migrate `test_credits_deal_buyer_cli.py` and the cookbook (D7).
      *Done.* Both buys in the scenario drop `--chain anvil`; its buyer
      configures only `[chains.anvil]`. The cookbook's command drops it and
      says where the chain and key come from. Not run locally.
- [x] 1.5 Versions (design "Versions"), wheels, relocks of the buying
      libraries, `domains/apicredits/buyer`, `domains/apicredits/storefront`,
      and `e2e-tests`. Run `make test-api-buying`, `-alkahest`,
      `-arkhai-payments`, `make -C domains/apicredits test-buyer`,
      `make -C domains/apicredits/storefront test`; on a clean copy
      `make check-packaging`, `make check-comment-hygiene`,
      `make check-change CHANGE=derive-buyer-settlement-inputs`, and
      `make -k test`. One fresh-context compliance check of the diff.
      *Done.* `arkhai-api-buying` 0.3.0, `arkhai-api-buying-alkahest` 0.2.0,
      `arkhai-api-buying-arkhai-payments` 0.1.2, `arkhai-apicredits-buyer`
      0.8.0 (design, "Versions"); six projects relocked. The fresh-context
      check found no blocking defect; its findings are fixed, and its note
      that one ambiguous listing ends a `--yes` buy is in design "Risks". The
      final code's evidence is validation 03.

### Review round 1

The owner approved fixing the external review's findings. The section was
rebased onto `keep-buyer-credentials-private`'s review round, which took
`arkhai-api-buying-arkhai-payments` 0.1.1, so this change's bump is 0.1.2.

- [x] R1.1 **Explicit prices across mechanisms.** `buy` refuses explicit prices
      when the selected listings settle through more than one mechanism
      (`refuse_mixed_explicit_units`, D4); per-mechanism constraints were
      rejected because the core buyer's constraints carry one pair. Test:
      `test_buy_refuses_explicit_prices_across_mechanisms_of_different_units`,
      which reaches `run_buy` with (200, 300) for a payments listing on the
      reviewed commit.
- [x] R1.2 **Cookbook command.** `--service-name vllm-chat` became
      `--resource 'service_name="vllm-chat"'`. Both `market` commands the
      cookbook shows were parsed by the built plugin app: neither is refused
      as an unknown option, and the old form is.
- [x] R1.3 **Checks.** The round's suites and clean-copy checks passed, and a
      fresh-context check of the round found no defect; its two notes are in
      design "Deferred" and "Risks". The final code's evidence is validation 03.

### Pre-closeout review 02

- [x] P2.1 **The chain is chosen among the escrows the policy admits (F1).**
      `buy`'s proposal step chose a listing's chain from every escrow it
      accepted, so an escrow the buyer's policy could not negotiate, on a
      second configured chain, refused a `--yes` buy that had one usable
      chain; `negotiate`'s selection narrowed by mechanism, not by the policy's
      `compatible`, and had the same gap. Both now narrow by
      `policy_compatible_escrows` (`escrow_selection.py`) before choosing (D3),
      and the delta states it. Tests in
      `domains/api/buying-alkahest/tests/unit/test_buy_session.py`:
      `test_a_buy_chooses_among_the_chains_of_escrows_the_policy_admits` and
      `test_a_negotiation_chooses_among_the_chains_of_escrows_the_policy_admits`,
      each refused with exit 2 ("accepts several configured chains") before
      the fix.
- [x] P2.2 **No second escrow for an unrecorded creation (F5).** `settle
      --from` refuses before any chain call, exit 4, recording
      `escrow_create_refused`, when the run started a creation and recorded
      no escrow after it, except a creation that could not derive its release
      condition or returned no escrow (`escrow_creation_unresolved`, D5); the
      delta states it, and the missing recovery path is an unowned row. Tests:
      the parametrised
      `test_an_escrow_creation_is_unresolved_only_when_it_may_have_reached_the_chain`
      and, through the real run log,
      `tests/integration/test_resume.py`
      `test_a_creation_whose_outcome_was_never_recorded_funds_no_second_escrow`,
      which before the fix went on to derive a second escrow's terms.
- [x] P2.3 **The dead token filter (F6).** `select_escrow_entry` and its
      helpers lose `token_contract_filter`, which every caller passed as
      `None`; the preference context's field stays, set to `None`. The VM
      buyer's own copy is unchanged.
- [x] P2.4 **Documents (F2, F3, F4).** The proposal names each decision's
      destination and describes the wallet as D2 built it; the design's two
      deferrals and D5's gap are unowned rows; section 2 is the workflow's
      closeout as it now stands.

## 2. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in `openspec/README.md#this-repositorys-closeout-parts`, in that guidance's order.
Closeout changes documentation only; a part needing a code edit returns the
change to implementation.

- [x] 2.1 **Comment hygiene.** `change-workflow check change-names
      derive-buyer-settlement-inputs --base origin/dev`, `change-workflow
      check task-references derive-buyer-settlement-inputs --base
      origin/dev`, and `make check-comment-hygiene`, with the stale agent
      worktrees parked. The change-names check may report only the `owner`
      fields of the four exception rows of `docs/development/ARCHITECTURE.toml`
      (287, 295, 303, 311; row 220 of the change index), which the owner
      accepted for this change's triages, Comment hygiene, and every
      pre-commit of its closeout and archive cleanup (log seq 2: "Yes, accept
      and push"); any other report stops the step.
      *Note:* Run with the stale agent worktrees parked. `change-workflow
      check change-names --base origin/dev` reports only the four accepted
      `owner` lines (287, 295, 303, 311; log seq 2); `change-workflow check
      task-references --base origin/dev` and `make check-comment-hygiene`
      pass, and the pre-commit's history-wording check passes. The comments
      the change and its triage added describe the current system and name no
      change.
- [x] 2.2 **Import placement.** The imports section 1, its review round and
      P2 added are module-level, or their note records why not.
      *Note:* No commit of the change (`b8ded0ae1`, `e23dcc6b5`, `bd33bdb51`)
      adds an import below module level.
- [x] 2.3 **Documentation compliance.** Re-check D1–D7 against the placement
      rules and the record below, and D5's resume against
      `AlkahestBuyerStage`'s `submit_settlement` and `wait_settlement`
      collaborators, which `move-api-family-kit-into-domains` added.
      *Note:* D1–D7 are placed as the promotion record says, in the two
      deltas, the api-family companion and the cookbook. D5 holds against
      `AlkahestBuyerStage`'s `submit_settlement` and `wait_settlement`
      collaborators: they double the seller calls a resumed settlement makes
      after the escrow is resolved, and the escrow's identity still comes only
      from the run log's recorded `escrow_created`, with the
      unrecorded-creation refusal before any chain call. The deltas state
      current behaviour and record no decision history.
- [x] 2.4 **Narrative compression.** Shorten the notes of section 1, its
      review round and P2; the design's "Versions" table and task 1.5's
      counts give way to the latest validation.
      *Note:* Task 1.3's suite count, task 1.5's versions, counts and citation
      remark, and R1.3's counts give way to validation 03; the design's
      "Versions" table gains a note that later changes stepped those versions.
      The rounds' findings and tests stand, and their rationale is in D3, D4
      and D5.
- [x] 2.5 **Roadmap currency.** No roadmap goal names this gap; record that
      disposition.
      *Note:* No roadmap goal names this gap; nothing changes in
      `docs/development/ROADMAP.md`.
- [x] 2.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`, and the kit goal's
      graph line; `change-workflow check index`.
      *Note:* The row is `in closeout`, its notes the change's history. The
      kit goal's graph line, `compose-api-family-kit (archived) ──►
      keep-buyer-credentials-private (archived) ──►
      derive-buyer-settlement-inputs`, is unchanged: archive cleanup marks the
      change archived there. `change-workflow check index` fails only on
      `dev`'s own row on decision-history sentences, as it does on `dev`.
- [x] 2.7 **Packaging.** `change-workflow run pre-archive
      derive-buyer-settlement-inputs`: `make check-packaging`, then `make
      check-architecture-change` (the change owns no exception row).
      *Note:* `change-workflow run pre-archive
      derive-buyer-settlement-inputs`, worktrees parked, on the closeout's
      working tree over `4eb08c271`: `make check-packaging` passed, and `make
      check-architecture-change` found no row this change owns.
- [x] 2.8 **End-to-end pipeline.** Record the latest passing validation's run
      and that `e2e_credits_deal` bought without `--chain`.
      *Note:* From validation 03, of `bd33bdb51` over `dev` at `9755d0778`:
      pipeline run 47569443932 passed all four lanes — `e2e-vm` 1240,
      `e2e-bare-metal` 628, `e2e-apicredits` 4, `e2e-inference` 1 — and the
      native Ansible gate. `e2e_credits_deal` (`test_credits_full_deal`)
      bought without `--chain`, its buyer configuring only `[chains.anvil]`;
      the narrowing and the refusal P2.1 and P2.2 added are proven by their
      unit and integration tests. Helm passed; the local kind was waived on
      the owner's word (log seq 7), its `test` step stopping at the Linux-only
      bare-metal provisioning IaC suites. Closeout changes no code, so the
      evidence describes the code it archives.
- [x] 2.9 **Promotion.** Write `openspec/specs/api-family/architecture.md`'s
      note on where the buyer-side Alkahest stage derives each input (D2–D5);
      complete the record below.
      *Note:* Written in `openspec/specs/api-family/architecture.md`,
      "Mechanism stages": the Alkahest buyer stage takes no option and derives
      each input — the wallet from `[wallet]`, the chain among the configured
      chains its policy-negotiable escrows name, the token and its decimals
      from the selected escrow, explicit prices scaled after selection, and a
      resumed settlement's chain and escrow from the run, refusing after an
      unrecorded creation — each sentence read against `stage.py`, `chains.py`
      and `buy.py`. The deltas' requirements are the archive's to write. The
      record below names every decision, the roadmap and the index.
- [x] 2.10 **Guidance placement.** The change wrote no guidance; record that,
      and `make check-guidance`.
      *Note:* The change wrote no guidance: its commits touch none under
      `docs/guidance/` or `AGENTS.md` (the cookbook is a handbook). `make
      check-guidance` and `change-workflow check guidance` pass.
- [x] 2.11 **Documentation citations.** `make check-doc-citations
      CHANGE=derive-buyer-settlement-inputs` and `make check-citations
      CHANGE=derive-buyer-settlement-inputs CHANGE_BASE=origin/dev`; then
      `change-workflow openspec validate derive-buyer-settlement-inputs
      --strict`.
      *Note:* `make check-doc-citations` and `make check-citations ...
      CHANGE_BASE=origin/dev` pass; `change-workflow openspec validate
      derive-buyer-settlement-inputs --strict` reports the change valid.
      Neither delta's requirement is in the permanent specifications yet, so
      the archive adds both.
- [x] 2.12 **Archival.** `change-workflow openspec archive
      derive-buyer-settlement-inputs -y`, which merges the `api-family` and
      `buyer-orchestration` deltas.
      *Note:* Archived as
      `openspec/changes/archive/2026-12-05-derive-buyer-settlement-inputs/`.
      `api-family` gained "A buyer stage adds no mechanism override to a
      normal command" and `buyer-orchestration` "The API-credit buyer derives
      its Alkahest inputs", each once and word for word as its delta states
      it; no other requirement changed. The index row links the archive.
      *Correction (closeout review 04):* the permanent specifications were
      corrected after the archive, the delta under `specs/` keeping its
      wording as written. In `buyer-orchestration`, "The API-credit buyer
      derives its Alkahest inputs" now states the refusal as
      `escrow_creation_unresolved` applies it — the run's last creation,
      recorded with no escrow after it, unless `settle` ended it before
      funding (F2) — with a scenario for the exempt case, and its one-chain
      scenario carries the policy narrowing (F3); the older "A buyer funds
      only what it derives" scenario "A run is resumed with only an accepted
      proposal" excludes a started creation that may have funded one (F1). The
      api-family companion's "Mechanism stages" says the same as F2.

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1, D6 — the stage contributes no override option; the flags are gone without a window | `openspec/specs/api-family/spec.md` ("A buyer stage adds no mechanism override to a normal command"); `openspec/specs/buyer-orchestration/spec.md` ("The API-credit buyer derives its Alkahest inputs") |
| D2–D5 — wallet, chain, token, decimals, and escrow identity derived; the chain chosen among policy-negotiable escrows and the `--yes` refusal; explicit prices scaled after selection; no second escrow for an unrecorded creation | `openspec/specs/buyer-orchestration/spec.md` ("The API-credit buyer derives its Alkahest inputs"); `openspec/specs/api-family/architecture.md` (where the buyer-side Alkahest stage derives each input) |
| D7 — scenario and cookbook migrated | `docs/cookbooks/vllm-apicredits-seller.md`; test code |
| Deferred — a default settlement chain setting, per-mechanism explicit prices, recovery of an escrow whose creation went unrecorded | `openspec/changes/README.md`, the kit goal's "No change owns these yet." |
| Roadmap currency | None: no roadmap goal names this gap |
| Campaign index currency | `openspec/changes/README.md`: this change's row and the kit goal's graph line, and the three unowned rows its deferrals and review 02 added |
