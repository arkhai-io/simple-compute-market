# Implementation Tasks

One implementation section, then closeout. Decisions are cited as `D<n>` from
`design.md`; requirements by the delta that states them (`buyer-orchestration`,
`api-family`). The end-to-end scenarios are run by validation, not on the
implementing machine.

**Dependencies.** `compose-api-family-kit`, whose buying library this changes.

## 1. The private store, the scrubbed run log, and retrieval

Touches `domains/api/buying/src/arkhai_api_buying/` (`credentials.py` new;
`stages.py`, `buy.py`, `common.py`, `commands.py`, `settle.py`,
`settlement_composition.py`), `domains/api/buying-alkahest/src/arkhai_api_buying_alkahest/stage.py`,
their tests, `domains/apicredits/buyer/tests/`, `e2e-tests/tests/e2e/roles/buyer_cli.py`,
both API-credit scenarios, and `docs/cookbooks/vllm-apicredits-seller.md`.

- [x] 1.1 Add `arkhai_api_buying.credentials`: the `CredentialStore` protocol,
      `FileCredentialStore` under `runs_dir().parent / "buy-credentials"`
      (`0700` directory, `0600` file, atomic write, symlink and run-ID refusal),
      `public_fields`, and `DeliveryRunLog` (D1, D2; `buyer-orchestration` "A
      buyer's private credential store"). Unit tests with a temporary
      `XDG_STATE_HOME`: modes, atomic replace, symlinked directory and file
      refused, unsafe run ID refused, nested `tenant_credentials` scrubbed.
      *Done.* `credentials.py` holds the store, `public_fields`, and
      `DeliveryRunLog`; the store directory is `buy-credentials` beside
      `buy-runs` (D1). Reads also refuse a symlinked directory and turn an
      unreadable record into a path-only `CredentialStoreError`.
      `domains/api/buying/tests/unit/test_credentials.py`: modes, a
      second save, a loose directory tightened, symlinked directory (write
      and read) and file refused, unsafe run IDs, missing record and foreign
      scheme, a failed `os.replace` keeping the old record and no temporary,
      unreadable records, nested scrubbing, and a real `RunLog` file free of
      the secret.
- [x] 1.2 Give `BuyerSettlementComposition` a `credential_store`; record
      delivery through one helper used by `SettlementResume.finish` and `buy`:
      `credentials_delivered` with `key_id`, `base_url`, `balance`,
      `delivery_ref`, or `credentials_unsaved` with the error class, panel, and
      exit 8 (D2, D4). Wrap `buy`'s and `SettlementResume.open_log`'s logs in
      `DeliveryRunLog`; print the Alkahest submit response through
      `public_fields`. Update `test_settle.py` and `test_settle_credentials.py`.
      *Done.* `record_delivery` and `end_run` in `credentials.py`; `finish`
      and `buy` use both. The run's end and `credentials_unsaved` tolerate a
      run-log write failure when the key went unsaved, so the panel still
      shows (D4). `negotiate` wraps its log too. `test_settle.py`: stored
      reference, unsaved key with exit 8, and a key reaching neither store
      nor log still shown once.
- [x] 1.3 Add `credentials show --from <run-id> [--json]` to the command group,
      with the legacy run-log fallback (D3, D5; `buyer-orchestration` "A buyer
      retrieves a delivered credential by run"). Application-integration tests
      in `domains/apicredits/buyer/tests/` through the plugin's app: stored
      key, `--json`, legacy run, no delivery.
      *Done.* `commands.py` `_credentials_app`. Plugin tests in
      `test_settle_credentials.py` through `arkhai_apicredits_buyer.cli.app`:
      stored key (panel and `--json`), legacy run left unchanged, no
      delivery, unknown run, a foreign-scheme reference, and a removed
      record — each refusal exits 1.
- [x] 1.4 Canary test: `credits settle --from` with the secret in the submit
      response, a poll body, and the terminal status; it appears only in the
      store and the panel, not in the run log, captured logging, or other output
      (D6). Failed-write test: a symlinked store directory gives
      `credentials_unsaved`, the panel, and exit 8.
      *Done.* `test_the_secret_reaches_only_the_store_and_the_panel` and
      `test_a_failed_private_write_shows_the_key_once_and_exits_8`; the canary
      carries the submit, poll, and terminal bodies, which D2 records. The
      fresh `buy` path is tested by P2.2.
- [x] 1.5 `BuyerCli.credentials`; migrate `e2e_credits_deal` and
      `e2e_credits_payment_deal` to it (D7). Add retrieval to the cookbook's
      buyer section.
      *Done.* Both scenarios still wait on `credentials_delivered` and read
      the key through `BuyerCli.credentials`; the payment re-drive reads the
      event's top-level `key_id`. Not run locally; validation runs them.
- [x] 1.6 Versions (design "Versions"), wheels, relocks of the buying
      libraries, `domains/apicredits/buyer`, `domains/apicredits/storefront`,
      and `e2e-tests`. Run `make test-api-buying`, `-alkahest`,
      `-arkhai-payments`, `make -C domains/apicredits test-buyer`,
      `make -C domains/apicredits/storefront test`; on a clean copy
      `make check-packaging`, `make check-comment-hygiene`,
      `make check-change CHANGE=keep-buyer-credentials-private`, and
      `make -k test`. One fresh-context compliance check of the diff.
      *Done.* `arkhai-api-buying` 0.2.0, `arkhai-api-buying-alkahest` 0.1.1,
      `arkhai-apicredits-buyer` 0.7.0 (design, "Versions"), with floors on
      `arkhai-api-buying>=0.2.0`; six projects relocked. The fresh-context
      compliance check's fixes are in D1, D2, and D4, and its Typer-locals
      finding is deferred (design, "Deferred"). The final code's evidence is
      validation 05.

### Review round 1

The owner approved fixing the external review's findings. Each fix has a test
that fails on the section's commit `d5f855569`.

- [x] R1.1 **Secrets in error text.** `error_text` and `public_text` in
      `credentials.py`; `DeliveryRunLog` redacts strings and the secrets it
      has seen delivered; the payments stage, `payments.settle_negotiation`,
      the Alkahest resume's failure paths, and `buy` log and print through
      them (D2). `core_buyer` is unchanged. Tests:
      `test_error_text_never_quotes_a_seller_error_body`,
      `test_public_text_redacts_a_quoted_secret`,
      `test_the_delivery_run_log_redacts_secrets_inside_strings`, the
      payments library's
      `test_a_seller_error_body_never_reaches_the_settlement_events_or_reason`,
      and the plugin's
      `test_a_seller_error_carrying_the_secret_reaches_neither_log_nor_output`.
- [x] R1.2 **Check-then-use race.** A descriptor-relative walk, create,
      replace, and read; ancestors checked for ownership and others' writes;
      missing directories created `0700` (D1). Tests:
      `test_a_link_swapped_in_after_any_check_cannot_redirect_the_write`,
      `test_missing_directories_are_created_private`,
      `test_a_directory_others_can_write_is_refused`.
      *Correction (pre-closeout review 02, F4):* the swap test was deleted
      when `move-api-family-kit-into-domains` rewrote the module around the
      store's `open` parameter (its `7ee71829d`), as the case its replaced
      `Path.is_symlink` stood in for; the race is covered by the static-link
      cases `test_a_symlinked_directory_is_refused`,
      `test_a_symlinked_file_is_refused_on_write_and_read` and
      `test_a_symlinked_directory_is_refused_on_read`, which hold because the
      walk opens each component with `O_NOFOLLOW`.
- [x] R1.3 **Orphaned credential.** `record_delivery` and `end_run` keep the
      panel and name the file when the run log refuses the append, exiting 9;
      `credentials show` finds the key by run ID (D4). Tests:
      `test_a_saved_key_whose_run_log_refuses_the_append_is_shown_with_its_location`,
      `test_credentials_show_finds_a_saved_key_its_run_log_never_recorded`.
- [x] R1.4 **Unsafe record permissions.** `load` refuses a file not owned by
      the user or open to group or others (D1). Test:
      `test_a_record_others_can_read_is_refused` (0644, 0640, 0604).
- [x] R1.5 **Versions and evidence.** `arkhai-api-buying-arkhai-payments`
      0.1.1, since it now imports `error_text`; the plugin's floor follows.
      The store and run-log probes (R1.2–R1.4) and the finish probe (R1.3)
      fail on `d5f855569`'s code and pass with the fixes.
- [x] R1.6 **Fresh-context check of the fixes.** It found eleven items; ten
      are fixed and one is recorded:
      - an Alkahest status-poll error escaped uncaught with its body
        (`settle_status_failed`, exit 5;
        `test_a_status_poll_error_carrying_the_secret_reaches_neither_log_nor_output`);
      - `settle` printed the seller's reason unredacted
        (`test_a_seller_reason_is_printed_without_a_known_secret`);
      - a run log refusing a body that carries the key stopped the flow before
        the save (`DeliveryRunLog` best-effort for such bodies;
        `test_a_body_carrying_the_key_does_not_stop_the_flow_when_the_log_refuses_it`,
        `test_a_run_log_refusing_the_polled_body_still_saves_and_shows_the_key`);
      - walk errors other than refusals became tracebacks
        (`test_a_directory_that_cannot_be_opened_is_a_store_refusal`);
      - a failed directory `fsync` after the rename reported a saved key as
        unsaved (`test_a_failed_directory_sync_after_the_rename_still_counts_as_saved`);
      - interrupted saves left temporaries
        (`test_a_save_sweeps_temporaries_an_interrupted_save_left`);
      - a legacy copy won over a newer stored key
        (`test_credentials_show_prefers_the_stored_key_to_a_legacy_copy`);
      - `arkhai` was silently tightened, now refused when others can write
        (`test_a_group_writable_arkhai_directory_is_refused`);
      - this record's references and the plugin tests' blank lines.
      The text-redaction pattern's narrowness is recorded in D2 rather than
      widened: the body-carrying paths no longer depend on it.
- [x] R1.7 **Checks.** The round's suites and clean-copy checks passed; the final
      code's evidence is validation 05.

### Review round 2

The owner approved fixing the one remaining finding.

- [x] R2.1 **A torn delivery record hid a saved key.** A partial
      `credentials_delivered` line made `credentials show` refuse the run
      before its by-run-ID lookup. It now drops only a torn last record and
      validates the rest with core's own recovery resolution and `read_run`
      over a private copy (D4); `core_buyer` is unchanged. Tests:
      `test_credentials_show_recovers_a_key_whose_delivery_record_was_torn`
      (fails on `1541f5a3c`: exit 1, malformed run-log JSON),
      `test_credentials_show_still_refuses_a_torn_record_before_the_last`
      (the refusal it guards was already there; it fails on `1541f5a3c` only
      because it patches the new resolver), and the unit cases
      `test_only_a_torn_final_record_is_dropped` and
      `test_a_working_copy_never_holds_a_legacy_secret`.
- [x] R2.2 **Checks.** The round's suites and clean-copy checks passed; the final
      code's evidence is validation 05.

### Review round 3

The owner's review of round 2 found two defects in the torn-record fallback.

- [x] R3.1 **The migration lock was bypassable.** The fallback retried on any
      `RunLogError`, including `RunLogMigrationIncomplete`, and its working
      copy has no manifest. It now re-raises that error and checks
      `assert_migration_resolved` on the real directory before copying. Test:
      `test_credentials_show_honours_an_incomplete_migration_after_a_torn_append`
      (recovers the key on `fd1408b00`).
- [x] R3.2 **A completed malformed record was treated as torn.** Only an
      unterminated final fragment is dropped now. Test:
      `test_credentials_show_refuses_a_malformed_final_record_that_was_completed`
      (recovers on `fd1408b00`); the unit cases became
      `test_only_an_unterminated_final_fragment_is_dropped`.
- [x] R3.3 **Keeping a tear unterminated.** Narrowing the rule exposed that a
      later append (the run's end) completed the fragment into a malformed
      line, which the torn-record test showed. `DeliveryRunLog` now writes
      nothing after a failed append, dropping events once a key is seen and
      raising otherwise; a delivery after a failed append exits 9 (D4). Tests:
      `test_a_log_that_refused_an_append_writes_nothing_more`,
      `test_a_delivery_after_a_refused_append_is_reported_unrecorded`;
      `test_a_run_log_refusing_the_polled_body_still_saves_and_shows_the_key`
      now expects exit 9 and recovers the key through `credentials show`.
- [x] R3.4 **Checks.** The round's suites and clean-copy checks passed; the final
      code's evidence is validation 05.

### Review round 4

- [x] R4.1 **Concurrent saves removed each other's temporary.** Each save
      swept every `.<run>.json.*.tmp`, including a live writer's, which then
      failed its rename and reported an unsaved key. Saves now hold an
      exclusive `flock` on the store directory from before the temporary is
      created until after the sweep (D1). Test:
      `test_concurrent_saves_of_one_run_never_remove_each_others_temporary`
      pauses one writer before its rename and runs the other; on `10abf23c8`
      the paused writer fails with `FileNotFoundError`, and now both succeed
      and one record remains.
- [x] R4.2 **Checks.** The round's suites and clean-copy checks passed; the final
      code's evidence is validation 05.

### Pre-closeout review 02

- [x] P2.1 **Observers receive public status only (F1).** The
      Arkhai-payments stage handed the raw submit response, which carries the
      key once issuance is ready, to its progress observer; it now reports
      `settlement_submitted_event`: `escrow_uid`, `settlement_ref` and the
      response's `status` (D2). The delta carries `dev`'s scenario "Private
      delivery accompanies a settlement status" word for word. Test:
      `domains/api/buying-arkhai-payments/tests/unit/test_payments.py`
      `test_a_settled_submit_response_reaches_observers_as_its_status_only`,
      which proves the projection. Before the fix the module failed to
      import, which proves no behaviour. The call site in `settle_payment` is
      guarded by reading only: a test there needs seams `settle_payment`
      lacks (approval, submit and wait), an unowned row of the change index
      (pre-closeout review 04, F1).
- [x] P2.2 **A fresh buy keeps the secret out of its run log (F5).** Test:
      `domains/apicredits/buyer/tests/test_negotiate_cli.py`
      `test_a_fresh_buy_keeps_the_delivered_secret_out_of_its_run_log`, a
      `credits buy` whose settlement poll and result carry the key: the run
      log records the poll and `credentials_delivered` without the secret,
      and the store holds it.
- [x] P2.3 **Documents (F2, F3, F6, F7).** The four deferred items are
      unowned rows of the change index; D2 and D3 list the fields the code
      records and prints; the store requirement states the ancestor rule the
      code applies (another non-root owner refused, a sticky directory
      admitted); section 2 is the workflow's closeout as it now stands.

## 2. Closeout

Per `arkhai-change-workflow`'s guidance, "Closeout", with this repository's parts in `openspec/README.md#this-repositorys-closeout-parts`, in that guidance's order.
Closeout changes documentation only; a part needing a code edit returns the
change to implementation.

- [x] 2.1 **Comment hygiene.** `change-workflow check change-names
      keep-buyer-credentials-private --base origin/dev`, `change-workflow check
      task-references keep-buyer-credentials-private`, and `make
      check-comment-hygiene`, with the stale agent worktrees parked. The
      change-names check, measured against `origin/dev`, may report only the
      `owner` fields of the four exception rows of
      `docs/development/ARCHITECTURE.toml` (287, 295, 303, 311; row 220 of
      the change index), which the owner accepted for this change's triages,
      Comment hygiene, and every pre-commit of its closeout and archive
      cleanup (log seq 5: "Yes, accept and push"); any other report stops the
      step.
      *Note:* Run with the stale agent worktrees parked. `change-workflow
      check change-names --base origin/dev` reports only the four accepted
      `owner` lines (287, 295, 303, 311; log seq 5); `change-workflow check
      task-references --base origin/dev` and `make check-comment-hygiene`
      pass, and `make check-repository`'s history-wording check passes.
      Reviews 02 and 04 read the change's comments and found none describing
      history or naming a change.
- [x] 2.2 **Import placement.** The imports section 1, its review rounds and
      P2.1–P2.2 added are module-level, or their note records why not.
      *Note:* No commit of the change (`d5f855569`, the four review rounds,
      `6b1120dcd`) adds an import below module level.
- [x] 2.3 **Documentation compliance.** Re-check D1–D7 against the placement
      rules and the record below, and D1's store against
      `FileCredentialStore`'s `replace`, `fsync` and `open` parameters, which
      `move-api-family-kit-into-domains` added (its D8).
      *Note:* D1–D7 are placed as the promotion record says, in the
      `buyer-orchestration` and `api-family` deltas and the api-family
      companion; D7 is test code. D1 is true of `FileCredentialStore` with its
      `replace`, `fsync`, and `open` parameters, which now default to `os`'s:
      the walk, the temporary file, the rename and the `flock` stand, and D1
      gains a sentence naming the parameters. The deltas state current
      behaviour and record no decision history, as `dev`'s rationale rule
      (#431) asks. The design's "Versions" table gains a note that later
      changes stepped those versions.
- [x] 2.4 **Narrative compression.** Shorten the notes of section 1, its
      review rounds and P2.
      *Note:* Section 1's and the review rounds' check notes give way to
      validation 05; the fresh-buy remark under 1.4 points at P2.2; task 1.6's
      citation remark, which described destinations not yet archived, is gone.
      The rounds' findings and tests stand, and their rationale is D1, D2, and
      D4's "Rejected (on review)".
- [x] 2.5 **Roadmap currency.** No roadmap goal names this gap; record that
      disposition.
      *Note:* No roadmap goal names this gap; nothing changes in
      `docs/development/ROADMAP.md`.
- [x] 2.6 **Campaign index currency.** This change's row in
      `openspec/changes/README.md`, status `in closeout`; `change-workflow
      check index`.
      *Note:* The row is `in closeout`, its notes the change's history. The
      kit goal's graph names the change, in `compose-api-family-kit
      (archived) ──► keep-buyer-credentials-private ──►
      derive-buyer-settlement-inputs`, and is unchanged: archive cleanup
      marks the change archived there and releases its dependent (corrected
      at closeout review 06, F1). `change-workflow check index` fails
      only on `dev`'s own row on decision-history sentences, whose regex holds
      unescaped pipes, as it does on `dev`.
- [x] 2.7 **Packaging.** `change-workflow run pre-archive
      keep-buyer-credentials-private`: `make check-packaging`, then `make
      check-architecture-change` (the change owns no exception row).
      *Note:* `change-workflow run pre-archive
      keep-buyer-credentials-private`, worktrees parked, on the closeout's
      working tree over `530d5365a`: `make check-packaging` passed every
      check, and `make check-architecture-change` found no row this change
      owns.
- [x] 2.8 **End-to-end pipeline.** Record the latest passing validation's run
      and that `e2e_credits_deal` and `e2e_credits_payment_deal` exercised
      retrieval.
      *Note:* From validation 05, of the merged `HEAD` `89f662d4c`: pipeline
      run 47551572496 passed all four lanes — `e2e-vm` 1240, `e2e-bare-metal`
      628, `e2e-apicredits` 4, `e2e-inference` 1 — and the native Ansible
      gate. `e2e_credits_deal` (`test_credits_full_deal`) and
      `e2e_credits_payment_deal` (its three tests) exercised retrieval through
      `credentials show`, and the payment deal ran the Arkhai-payments stage
      P2.1 changed. Helm passed; the local kind was waived on the owner's word
      (log seq 12), its `test` step stopping at the Linux-only bare-metal
      provisioning IaC suites. Closeout changes no code, so the evidence
      describes the code it archives.
- [x] 2.9 **Promotion.** Confirm `openspec/specs/api-family/architecture.md`,
      "Mechanism stages", already names the private credential store and the
      non-secret reference the run log records; complete the record below.
      *Note:* `openspec/specs/api-family/architecture.md`, "Mechanism stages",
      already names the private credential store
      (`arkhai_api_buying.credentials`) and the non-secret reference the run
      log records. The deltas' requirements are the archive's to write. The
      record below names every decision, the roadmap and the index.
- [x] 2.10 **Guidance placement.** The change wrote no guidance; record that,
      and `make check-guidance`.
      *Note:* The change wrote no guidance: its commits touch none under
      `docs/guidance/` or `AGENTS.md` (the cookbook is a handbook). `make
      check-guidance` and `change-workflow check guidance` pass.
- [x] 2.11 **Documentation citations.** `make check-doc-citations
      CHANGE=keep-buyer-credentials-private` and `make check-citations
      CHANGE=keep-buyer-credentials-private CHANGE_BASE=origin/dev`; then
      `change-workflow openspec validate keep-buyer-credentials-private
      --strict`.
      *Note:* `make check-doc-citations` and `make check-citations ...
      CHANGE_BASE=origin/dev` pass; `change-workflow openspec validate
      keep-buyer-credentials-private --strict` reports the change valid.
      `change-workflow run --base origin/dev pre-commit`, worktrees parked:
      the tasks, skills, spec-index, decisions, task-references and guidance
      checks, strict validation and `make check-repository` pass; the
      change-names check reports only the four accepted lines (2.1), and the
      index check only `dev`'s own row (2.6).
- [x] 2.12 **Archival.** `change-workflow openspec archive
      keep-buyer-credentials-private -y`, which merges the `api-family` and
      `buyer-orchestration` deltas.
      *Note:* Archived as
      `openspec/changes/archive/2026-12-05-keep-buyer-credentials-private/`.
      No requirement the deltas add was already in the permanent
      specifications: `api-family` gained "The buying library keeps a
      delivered credential private", and `buyer-orchestration` gained "A
      buyer's private credential store", "A buyer retrieves a delivered
      credential by run" and "A failed private write does not lose a
      delivered credential" and took the modified "Buyer evidence is
      separate from private delivery", each once and as its delta states it,
      `dev`'s scenario "Private delivery accompanies a settlement status"
      among the modified one's. The index row links the archive. Ticked at
      closeout review 06's triage (F2).

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 — a private buyer credential store behind a scheme-naming interface; the file store's modes, atomic write, and refusals | `openspec/specs/buyer-orchestration/spec.md` ("A buyer's private credential store"), written by the archive; `openspec/specs/api-family/architecture.md`, "Mechanism stages", which names the store and the non-secret reference the run log records |
| D2 — `credentials_delivered` without the secret; every recorded status body scrubbed; observers given public status only | `openspec/specs/buyer-orchestration/spec.md` ("Buyer evidence is separate from private delivery"); `openspec/specs/api-family/spec.md` ("The buying library keeps a delivered credential private") |
| D3, D5 — retrieval by run, the legacy fallback, no rewrite | `openspec/specs/buyer-orchestration/spec.md` ("A buyer retrieves a delivered credential by run") |
| D4 — a failed write shows the key once, records `credentials_unsaved`, exits 8; a saved key the run log cannot record is shown with its path, exits 9, and is found by run ID | `openspec/specs/buyer-orchestration/spec.md` ("A failed private write does not lose a delivered credential") |
| D6 — the secret reaches only the panel | `openspec/specs/api-family/spec.md` ("The buying library keeps a delivered credential private") |
| D7 — scenarios retrieve through the command | Test code only (`e2e-tests/tests/e2e/roles/buyer_cli.py`) |
| Deferred — keyring store, legacy migration, `secret` in the core role's refused fields, Typer's frame locals | `openspec/changes/README.md`, the kit goal's "No change owns these yet." |
| Roadmap currency | None: no roadmap goal names this gap |
| Campaign index currency | `openspec/changes/README.md`: this change's row, `in closeout`, and the five unowned rows its design's deferrals and review 04 added; the kit goal's graph edge to `derive-buyer-settlement-inputs`, marked at archive cleanup |
