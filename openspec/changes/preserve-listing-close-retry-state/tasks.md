# Tasks

Every section's verification runs the repository's functional checks through
`change-workflow run pre-commit preserve-listing-close-retry-state --base dev` before its
commit. No code, comment or test names a task, a section, a decision or a change
document. Every value a test records is synthetic, and every fixture is local and
deterministic: no test sleeps, reads the wall clock to cross a second, or reaches a
registry.

This change removes the timing-dependent failure that also stops the full local
validation of `verify-reserved-delivery-before-service`, a change on its own branch. That
change takes the correction from `dev` once this one has landed; nothing here edits it.

## 1. The replay guard never dispatches a recorded request over another row

Delivers the guard's rule for a `RECORDED` request whose retained row was admitted under
another resolution (D5; the delta's scenarios "A close admitted before the route was
recorded is retried while its lease is held" and "… after its lease"). Touches
`tools/request-replay` alone.

- [x] 1.1 In `tools/request-replay/src/request_replay/guard.py`, resolve a `RECORDED` entry whose row is not `RECORDED` before the reclaim: with the row's lease held, `InProgress`; otherwise take the store's `conclude` step, which leaves such a row unchanged, and answer `Expired` where it returns no row of this request, else `OutcomeUnknown`. The changed-content refusal, each expiry, and every other resolution's path stay as they are. No store, schema or stored form changes (D5). Verify by 1.2.
- [x] 1.2 Add the rule's cases to `tools/request-replay/tests/rules.py`, which the unit suite runs over the in-memory store and the integration suite over the sqlite3 and SQLAlchemy stores, with injected time: from a `RERUN` row whose lease has ended, two `RECORDED` retries are each `OutcomeUnknown`, dispatch nothing and leave the row equal to what it was; with its lease held, `InProgress`; under another hash, `ChangedReuse`; at the row's expiry, `Expired`; and a later `RERUN` retry of the untouched row reclaims it (D4, D5). Verify with `make -C tools/request-replay test` (type check, unit, library integration).
- [x] 1.3 Describe the rule in the guard's module docstring, in the `conclude` docstring of `tools/request-replay/src/request_replay/store.py` where it says which rows the step changes, and in `tools/request-replay/README.md`, "Admission": its table's `InProgress`, `OutcomeUnknown` and `Expired` rows and the prose below it, as the guard's permanent behaviour for a route whose declaration changes (D5). Verify by reading each against 1.2's cases.
- [x] 1.4 Bump `arkhai-request-replay` in `tools/request-replay/pyproject.toml` from 0.1.0 to 0.1.1 and relock with `make lock` (D5). Verify with `make check-version-bumps CHANGE_BASE=dev` and `make check-packaging`.
- [x] 1.5 Verification point: `make -C tools/request-replay test` (unit and library integration) and the functional checks.
  End-to-end: none retries a request across a changed declaration, and none is owed: the stores' library integration proves the rule at the lowest level that shows it.

Evidence. `make -C tools/request-replay test`: type check, 84 unit and 111 library
integration passed. Run against the previous guard, four of the new unit cases failed. The
functional checks passed (note under 4.7).

Triage fix (36 F2). A `RECORDED` retry whose `RERUN` row is reclaimed between its read and
its concluding write is answered `InProgress`. The new interleaving in
`tools/request-replay/tests/rules.py` fails against `9ce8700d2` (1 failed, 33 passed over
the in-memory store) and passes with the fix.

## 2. The listing write recognises a repeated close and names a failure before its commit

Delivers the listing write's answer and its failure type, with the version and pin moves
they force (D3, D7's `core/storefront` part, D4, D5; the delta's "A repeated close changes
nothing a completed close recorded", its listing statements, and the scenarios "A seller
closes a listing reconciliation closed" and "Reconciliation repeats a seller's close").
Touches `core/storefront`, and the versions of the packages pinning it or its dependents:
the kit pins core exactly and four packages pin the kit exactly, so the tree resolves only
when all move together. Each takes its one version step here, and sections 3 and 4 take
no other.

- [x] 2.1 In `core/storefront/src/core_storefront/sqlite_client.py`, make `write_listing_update` write nothing and return `False` when the status asked for is `closed`, the listing is stored closed with the reason this write would record after a seller's close has kept its own, and no column but `updated_at` is otherwise supplied; it returns `True` in every other case, a listing the database does not hold included. `SQLiteClient.update_listing` returns that answer. `upsert_listing` is unchanged (D3). Verify by 2.3.
- [x] 2.2 Define `ListingWriteNotCommitted`, a subclass of `sqlite3.OperationalError`, in `core/storefront`, and raise it from `SQLiteClient.update_listing`, chained to its cause, for a `sqlite3.OperationalError` met before `commit` by a write asking `closed`. The commit is outside the wrapped part, and any other write raises as today (D7). Verify by 2.3.
- [x] 2.3 Extend `core/storefront/tests/integration/test_listing_closure.py` (library integration, real SQLite): each row of D3's table with injected time moved between the writes, asserting the answer and the whole stored row, `updated_at` included; a supplied `updated_at` on a repeat; a repeat with another column; a listing the database does not hold. Over real locks and independent connections: another connection's write lock raises `ListingWriteNotCommitted` and leaves the listing open; another connection's open read, under the rollback journal, fails the commit as an `sqlite3.OperationalError` that is not `ListingWriteNotCommitted`. Each hold is released by the test (D4, D7). Verify with `make -C core/storefront test` (unit and library integration).
- [x] 2.4 Move the versions and exact pins (D5): `arkhai-core-storefront` 0.22.0 to 0.23.0; `arkhai-kit-capacity-publication` 0.14.1 to 0.15.0, pinning `arkhai-core-storefront==0.23.0`; `arkhai-apicredits-storefront` 0.25.0 to 0.26.0, `arkhai-bare-metal-storefront` 0.34.0 to 0.34.1, `arkhai-vms-storefront` 0.33.0 to 0.33.1 and `arkhai-compute-provisioning-service` 0.31.0 to 0.31.1, each pinning `arkhai-kit-capacity-publication==0.15.0`, the last in its development dependencies; and the VM storefront's `arkhai-bare-metal-storefront==0.34.1`. Relock with `make lock`. Where `dev` has moved one of these versions, take the same step from the merged base. Verify with `make check-version-bumps CHANGE_BASE=dev`, `make check-locks` and `make check-packaging`.
- [x] 2.5 Verification point: `make -C core/storefront test` (unit and library integration), and `make -C domains test-storefront` and `make -C domains test-bare-metal` (unit and application integration) for the callers that ignore the answer: the VM storefront's refreshes, capacity-event close and reopen, claim, refund, delivery and failure policy; then the functional checks.
  End-to-end: `e2e_compute_dynamic_listings` closes and reopens listings through this write on capacity events, and `e2e_bare_metal_publication` through a publication pass. Neither repeats a close; none is owed for the repeat, which the library integration proves.

Evidence. `make -C core/storefront test`: 319 passed (unit and library integration).
`make -C domains test-storefront` and `test-bare-metal`: every suite passed (unit and
application integration). `make check-version-bumps CHANGE_BASE=dev`, `make check-locks` and
`make check-packaging` passed; `origin/dev` at 366cce5dc moves none of these versions. The
end-to-end line above holds: no scenario repeats a close.

Triage fix (27 F2 / 36 F5). The listing write opens its connection through the private
`SQLiteClient._connect_listing_write`; the three real-lock tests, two here and one in
section 3's suite, override it with no busy timeout and assert it was used (D4).

## 3. A repeated close repairs only what is missing

Delivers the shared close's registry selection, recording and answer on a repeat, and its
binding check's failure type (D2, D7's kit part, D4; the delta's added requirement, its
registry statements, and the modified "Registries converge on each listing's local
status"). Touches `kit/capacity-publication` alone.

- [x] 3.1 In `kit/capacity-publication/src/market_capacity_publication/publication.py`, declare `PublicationRepository.update_listing` as answering whether it wrote, and have `PublicationRuntime.close` take a `False` as a repeat. On a repeat, read the configured registries' records and select, record and answer by D2's table: those whose record disagrees, alone, each outcome recorded; where none disagrees but one has no record, a probe of each with none for a seller's close and nothing for a reconciliation close, only a success recorded; nothing sent and no client opened where every record is `unpublished`; every registry where none has a record or they cannot be read, only a success recorded. Answer `closed` where a configured registry's record is `unpublished`, otherwise by the answers received, and `skipped` with publication disabled. Log a probe that failed. A first close, `reopen`, `publish`, `reconcile`'s counting, convergence and `retire_unheld` are unchanged (D2). Verify by 3.3 and 3.4.
- [x] 3.2 In the same `close`, raise `ListingWriteNotCommitted` for a `sqlite3.OperationalError` from its call to `_require_persisted_binding`; the helper, which publish and reopen also call, is unchanged (D7). Verify by 3.4.
- [x] 3.3 Give the unit doubles the write's answer: `Repository` in `kit/capacity-publication/tests/unit/test_publication.py` and `_Repository` in `kit/capacity-publication/tests/unit/test_registry_convergence.py` answer `False` for a repeat as the real write does (D4). The existing first-close, reopen, convergence and sweep tests pass with no expectation changed.
- [x] 3.4 Add `kit/capacity-publication/tests/integration/test_repeated_close.py` (library integration, the real `SQLiteClient` over a migrated database and a registry double counting its calls) and add `tests/integration` to `testpaths` in `kit/capacity-publication/pyproject.toml`, so `make test` runs it. Cases (D4), each asserting the calls, every publication record and the answer: two registries with mixed records, the disagreeing one answering and failing; every record `unpublished`, one registry unreachable; one `unpublished` and one with no record, where a seller's repeat probes it, a failed probe writes no record, and a reconciliation repeat sends nothing; a disagreeing record beside a missing one; no record at all, and unreadable records, where a failure writes none and leaves an `unpublished` record as it is; a record at a URL no longer configured; a repeat after the records turned `published`; a seller's close of a listing reconciliation closed, sent as a first close; publication disabled; a local read or write that fails, calling no registry; an operational error before the commit raised as `ListingWriteNotCommitted` from the binding check, through a hooks double, and from the listing write; and the convergence pass that repairs a missed close. Verify with `make -C kit test-capacity-publication`.
- [x] 3.5 Verification point: `make -C kit test-capacity-publication` (unit and library integration), `make -C domains test-storefront` and `make -C domains test-bare-metal` (unit and application integration), whose storefronts compose this close; then the functional checks.
  End-to-end: `e2e_bare_metal_publication` closes and reopens a listing at a real registry through this runtime, and `e2e_bare_metal_mock_deal` closes a held machine's listing through it: they show a first close and a reopen unchanged. No scenario repeats a close with a registry down, and none is owed: the library integration proves the selection.

Evidence. `make -C kit test-capacity-publication`: 166 passed (unit and library
integration), the 25 repeated-close cases among them. `make -C domains test-storefront` and
`test-bare-metal`: every suite passed. The kit's development dependencies gained
`arkhai-injected-time`, `arkhai-kit-identity` and `arkhai-kit-schema-migrations`, which the
new tests import. Three lock tests (two in `core/storefront`, one in the kit) wait out
SQLite's own busy timeout, as D4 asks, although the testing guidance allows real time only to
prove a timeout; the round's review weighs it. The end-to-end line above holds.

Triage fix (27 F3 / 36 F7). The kit's two unit doubles answer every listing write `True`
and hold no repeat rule (D4).

Returned to planning by the pre-closeout triage (55 F1). A repeat writes its outcomes from
the records it read before sending, so a late failure can replace the success an
overlapping repeat recorded, against the delta's added requirement. The design now has the
repeat write only over a record that does not say `unpublished` (D2, 55 F1), with a
deterministic test (D4). It needs an option on the publication write in `core/storefront`
and its use in the kit, which section 4b plans. First closes and publication passes are
unchanged.

## 4. The API-credit close answers an exact retry from its recorded outcome

Delivers the route's `RECORDED` declaration, its composition seams, its retryable 503 and
its fixed-detail 500, proven through the canonical client under injected time (D1, D4, D5,
D7; the delta's added requirement, its route statements, and the scenarios "A close is
retried after a later write", "A failed close is retried", "A new close repairs a registry
that missed the close", "A close fails before the listing is written" and "A close's
response cannot be recorded"). Touches `domains/apicredits/storefront` and
`docs/guidance/repository/published-packages.md`.

- [x] 4.1 In `domains/apicredits/storefront/src/apicredits_storefront/admission.py`, declare `close_listing` `RECORDED` and remove the comment that reasons from a re-run; move its row in the route-declaration unit test with it (D1; since the merge of `dev`, the declaration is in the storefront's `openapi.json` and the test is `test_operation_declarations.py`). Verify with that unit test.
- [x] 4.2 Add the two seams to `ApiCreditCompositionSeams` in `domains/apicredits/storefront/src/apicredits_storefront/server.py`: a registry-client factory, defaulting to `_make_registry_client`, which the lifespan holds in `container.py` and `clear_lifespan_state` clears, and which `build_publication_runtime` in `services/publication_service.py` uses, with `_make_registry_client` where no lifespan holds one; and the listing close, defaulting to `close_order`, which `ListingService` takes through its constructor in place of its import inside `close_listing`. Startup's dispute-descriptor read keeps its production client (D4). Verify by 4.4 and by `test_publish_reconcile.py` passing unchanged.
- [x] 4.3 Answer the route's failures (D7): `close_order` in `services/publication_service.py` raises `ListingWriteNotCommitted` for a `sqlite3.OperationalError` from its `binding_for_listing` read; the close route in `controllers/listings_controller.py` catches that type alone and answers 503 with D7's `listing_close_incomplete` body, and loses its catch-all, so the admission core answers any other failure its signed 500 with the fixed detail. The 400 for a `ValueError` stays, and no other route changes. Verify by 4.5.
- [x] 4.4 Rework the close in `domains/apicredits/storefront/tests/integration/test_exact_retries.py` (application integration through the canonical client): it leaves the double-dispatch cases, and the completeness test passes without it. Registries are enabled at `.invalid` URLs with their authority pins, `use_registry_dispute_authorities` is off, and a registry double is supplied through 4.2's factory. Injected time moves before the later write and again before the retry. With a registry converged, and with one unreachable at the first close, each after a pause and after a resume: the exact retry answers the first response, the domain state equals the state before it, and the double's calls counted immediately before and after it are equal; a new close under a new request ID then repairs the registry that missed it, and sends nothing to a converged one. A row admitted as `RERUN`, stored in the storefront's replay table, is answered `request_in_progress` while its lease is held and `exact_retry_outcome_unknown` after, twice, with no write or call; so is a close whose response could not be recorded, after its lease (D1, D4, D5). Verify with `make -C domains/apicredits/storefront test`.
- [x] 4.5 Add the failure answers to the same module (application integration): with the listing's binding table renamed after startup, the composed close answers 503 `listing_close_incomplete`, tells no registry and leaves the listing open; with a close collaborator supplied through 4.2's seam, `ListingWriteNotCommitted` answers that 503, and a plain `sqlite3.OperationalError` and an error of another kind each answer the signed 500 with the fixed detail and none of the error's text; each answer is replayed by the exact retry without calling the collaborator again; a `ValueError` still answers 400 (D4, D7). Verify with `make -C domains/apicredits/storefront test`.
- [x] 4.6 In `domains/apicredits/storefront/pyproject.toml`, raise `arkhai-core-storefront` to `>=0.23.0` and move `arkhai-request-replay` from the development dependencies to the runtime ones at `>=0.1.1`, with a comment giving its reason as a property of the guard; add `arkhai-request-replay` to the internal dependencies of `arkhai-apicredits-storefront` in the table of [`published-packages.md`](../../../docs/guidance/repository/published-packages.md); relock with `make lock` (D5). The package's version moved in 2.4 and takes no second step. Verify with `make check-version-bumps CHANGE_BASE=dev`, `make check-packaging`, and `make test-release-tooling TESTS=scripts/tests/test_publish_matrix.py`.
- [x] 4.7 Verification point: `make -C domains/apicredits/storefront test` (unit and application integration), run twice to show no dependence on when its calls fall, and the functional checks.
  End-to-end: `e2e_credits_deal` and `e2e_credits_payment_deal` run the composed storefront over the new seams' defaults; neither closes a listing or retries a request exactly, and none is owed: the application integration drives the real route, admission core and database.

Evidence. `make -C domains/apicredits/storefront test`: 335 passed, twice (unit and
application integration); `test_exact_retries.py` alone, 19 passed.
`make test-release-tooling TESTS=scripts/tests/test_publish_matrix.py`: 204 passed.

Correction to 4.4: a resume republishes the closed listing, so after it each registry's record
says `published` or `failed`, and a new close reaches both. "Sends nothing to a converged one"
is shown after a pause. Cases with both registries unreachable were added, so a recorded
`error` is replayed. The end-to-end line above holds.

Functional checks, for sections 1-4 together: `change-workflow run pre-commit
preserve-listing-close-retry-state --base dev` passed over the whole tree (`make test` and the
repository checks). It needs the pinned tools selected: `mise x bun@1.4.4 rust@1.100.1
helm@4.3.0 conda:make@4.4.1 --`. Without them it failed on a missing Rust toolchain, then on
release-tooling tests that need that `make` and Helm. An earlier attempt also reported a
docstring's history wording, since reworded.

Triage fixes (36 F1, 27 F4 / 36 F8). A typed-client test in `test_exact_retries.py`: a
registry client that cannot be opened after the local close answers `error` without the
failure's text, and the exact retry replays it without calling the factory; D7 says so.
The behaviour is unchanged, so the test is no fail-before proof. The dependency comment
states the guard's rule.

## 4a. The provisioning image installs its Ansible collections offline

Delivers D8: the image build asks Galaxy for nothing, so the pipeline evidence no longer
depends on it. Everything is taken from `1d03accdb` on `origin/dev`, whose parent holds
the same text as this branch in every file named here. Touches
`provisioning/compute/service`, the public-content check in `scripts/`, `.gitattributes`
and three documents; no package's version, no lock, and nothing sections 1-4 delivered.
All of it is one commit, since the public-content check holds each commit to the list that
commit carries.

- [x] 4a.1 Take whole from `1d03accdb`, with `git checkout 1d03accdb -- <path>`: `scripts/check_public_content.py`, `scripts/tests/test_check_public_content.py`, `reviewed-binaries.toml` in `scripts/`, `.gitattributes`, `provisioning/compute/service/collections/`, `provisioning/compute/service/Dockerfile.dockerignore` and `provisioning/compute/service/tests/unit/test_image_collections.py`. Edit none (D8). Verify that `git diff 1d03accdb -- <those paths>` is empty and that `sha256sum` of each archive is its entry's `sha256`.
  **Done.** `git diff 1d03accdb` over those paths is empty, and each archive's SHA-256 is its entry's.
- [x] 4a.2 In `provisioning/compute/service/Dockerfile`, take `1d03accdb`'s text from the comment "Keep Ansible in its own venv" to the comment "The lock is used as committed": the `curl` layers go, and the bind-mounted `ansible-galaxy collection install --offline` comes in. Keep the rest of the file, `ANSIBLE_ROLES_PATH` and `ANSIBLE_COLLECTIONS_PATH` included (D8). Verify with `test_image_collections.py`, and with `make test-provisioning-iac`, whose `test_relay_assets.py` reads the roles path.
  **Done.** Only the named range changed. `test_image_collections.py` (unit): 4 passed. `make test-provisioning-iac`: 35 passed, 19 skipped; its `test_relay_assets.py`, run alone, 9 passed.
- [x] 4a.3 Take `1d03accdb`'s text for what describes this alone: the "No credentials" row of `AGENTS.md`, "Exceptions to shared guidance"; the collections bullet of `docs/guidance/repository/images.md`; and the binary-file sentences of `openspec/specs/market-change-workflow/README.md`, "Public repository content checks". Leave out the environment-read rows beside them, whose check this branch does not have (D8). Verify with `make check-guidance` and `make check-doc-citations CHANGE=preserve-listing-close-retry-state`.
  **Done.** `make check-guidance` and `make check-doc-citations CHANGE=preserve-listing-close-retry-state` passed. The environment-read rows are left out.
- [x] 4a.4 With the section staged, run `make check-public-content`: it passes, and no finding is suppressed ([`market-change-workflow`'s "Public repository content checks"](../../specs/market-change-workflow/README.md#public-repository-content-checks)). The guarded push runs both checks again over the commit.
  **Done.** `make check-public-content` passed with the section staged, its content check and its gitleaks check; nothing was suppressed.
- [x] 4a.5 Verification point: `make test-release-tooling TESTS=scripts/tests/test_check_public_content.py` (unit); `make test-provisioning` (unit and integration), `test_image_collections.py` among it; `make build-e2e-native-gate`, then `make test-provisioning-iac-native` (system: the built image's own Ansible and collections, with no network but loopback); and the functional checks, with the pinned tools the note under 4.7 names. Record any that could not run as not run, with its reason.
  **Done**, all with the pinned tools and Buildx:
  - `make test-release-tooling TESTS=scripts/tests/test_check_public_content.py` (unit): 43 passed.
  - `make test-provisioning`: 756 unit and 721 integration passed.
  - `make build-e2e-native-gate`: the first build **failed** at the collection install, `Could not find /tmp/collections/*.tar.gz`. The session that took the files had a `0077` umask, so they were `0600`, and the bind mount gives them to root while the step runs as `appuser`. With the files at the checkout's usual `0664` and `0775` (no change Git records), the build passed and installed all four collections with `--offline`. The Dockerfile is `dev`'s text and is left as taken (D8); the gap is a row in `openspec/changes/README.md`.
  - `make test-provisioning-iac-native` (system) over that image: passed; its compute family gate reports 19 run, 0 failed, 0 skipped.
  - `change-workflow run pre-commit preserve-listing-close-retry-state --base dev`, under `umask 022`: passed, `make lock` changing nothing and `make test` passing, on tree `448be5a00`, which differs from the commit's by these notes and task marks alone.

  End-to-end, corrected: no lane selects `e2e_bare_metal_deal`, which needs a real host. The pipeline's `native-ansible-gate` job and its VM and bare-metal lanes build this image, so their reaching their tests shows the build without Galaxy; the VM lane's `e2e_deal` and the bare-metal lane's `e2e_bare_metal_mock_deal` run deals over it with mock provisioning. No scenario is added and none is owed. **The hosted pipeline has not run on this section's commit**; validation dispatches it.

  Handoff, for the implementation review:
  - The fresh-context check found no break outside the taken text. In that text it noted: `collections/README.md` says each archive's tests hold sample private keys, where it found PEM keys in two of the four; its "Changing a collection" steps are a procedure among description; and whether the requirement that the public-content checks refuse a private key needs a delta for archives admitted by digest. All are left as taken (D8). That check did not read every document the workflow loads.
  - The implementing session re-read, after it compacted, only the guidance bearing on this section.
  - The hosted run `52409894998`, on `dev`, is baseline evidence only. The results recorded for `0386056ba` are untouched. The full merge of `dev` remains owed.

Validation of the resulting commit gathers `local`, `helm` and `pipeline` anew, and an
independent implementation review reads it. The results recorded for `0386056ba`, failed
ones included, stay as they are and stand for no later commit. The full merge of `dev`
remains owed after the triage.

Triage of the round at `9ce8700d2`, evidence for its fixes in every section above.
Focused suites: `make -C tools/request-replay test`, type check, 85 unit and 113
library-integration passed; `make -C core/storefront test`, 319 passed (unit and library
integration); `make -C kit/capacity-publication test`, 166 passed (unit and library
integration); `make -C domains/apicredits/storefront test`, 336 passed (unit and
application integration). Hooks, on the tree of the fixes before these notes:
`after-functional-change` passed; `pre-commit-functional` passed (`local` evidence
attempt `20261231T090111.577932Z`); `pre-commit` passed. Three earlier attempts failed on
this machine's tools, not the change: no Cargo on `PATH`, GNU Make 4.3 (the three
parent-make output tests), and no Helm. The fresh-context check found one overstatement in
D7, that every handled fan-out failure answers `error`, which was corrected.

## 4b. A repeat's late failure leaves a recorded success

Delivers D2's "55 F1": a repeated close writes a registry's outcome only where the record
does not say `unpublished` at the moment of writing (the delta's added requirement, and its
scenario "A repeated close fails after another recorded success"). Touches the publication
write in `core/storefront` and the repeat in `kit/capacity-publication`. First closes,
reopens, publishes and publication passes write as before; their overlaps stay the unowned
row in `openspec/changes/README.md`.

- [x] 4b.1 In `core/storefront/src/core_storefront/sqlite_client.py`, give `SQLiteClient.upsert_publication` a keyword `keep_unpublished: bool = False`. When it is true, a stored row whose status is `unpublished` is left whole, `published_at`, payloads and error included; the test is a condition of the `ON CONFLICT … DO UPDATE` statement itself, with no read before it. A missing row is inserted and any other row replaced, as today, and without the option nothing changes. Say so in its docstring (D2, 55 F1). Verify by 4b.2.
- [x] 4b.2 Cover the option in `core/storefront/tests/integration/test_published_payloads.py` (library integration, real SQLite, injected time moved between the writes). With it, over an `unpublished` row a `failed` and an `unpublished` write each leave the whole row equal; over a `failed` row either is written; with no row it is inserted. Without it, a `failed` write replaces an `unpublished` row (D2, D4). Verify with `make -C core/storefront test`.
- [x] 4b.3 In `kit/capacity-publication/src/market_capacity_publication/publication.py`, add the option to `PublicationRepository.upsert_publication` and have `_repeat_close` alone ask for it, through `_record_closures` and `_record_results`; every other recorder leaves it unset. The selection, which failures are recorded, and the answer, taken from the records the repeat read and the replies it got, stay as they are. State the rule in `_repeat_close`'s docstring (D2, 55 F1). Verify by 4b.4.
- [x] 4b.4 Add the overlap to `kit/capacity-publication/tests/integration/test_repeated_close.py` (library integration, the real `SQLiteClient`). One registry's record says `failed`. The registry double holds the first repeat's reply; once it has been asked, a second repeat under the same runtime composition is sent, succeeds and records `unpublished`; injected time moves; then the held reply fails. The first repeat answers `error`, the whole record equals the one the second wrote, `list_publication_divergence` does not list the registry, and a convergence pass sends it nothing. Events alone order the two: no sleep and no scheduler timing ([`test-determinism.md`, "Tests wait on events, never on durations"](../../../docs/guidance/engineering/test-determinism.md#tests-wait-on-events-never-on-durations)). Show that it fails with 4b.3's use of the option removed, and record that result (D4). Verify with `make -C kit test-capacity-publication`, the existing cases passing with no expectation changed.
- [x] 4b.5 Move no version: `arkhai-core-storefront` 0.23.0 and `arkhai-kit-capacity-publication` 0.15.0 are this change's one step each, neither is released, and the kit's exact pin on core already names the version that gains the option (D5). Run `make lock`, which changes nothing. Verify with `make check-version-bumps CHANGE_BASE=dev` and `make check-packaging`.
- [x] 4b.6 Verification point: `make -C core/storefront test` and `make -C kit test-capacity-publication` (unit and library integration); `make -C domains test-storefront`, `make -C domains test-bare-metal` and `make -C domains/apicredits/storefront test` (unit and application integration), whose storefronts compose this write and close; then the functional checks, with the pinned tools the note under 4.7 names.
  End-to-end: `e2e_bare_metal_publication` and `e2e_bare_metal_mock_deal` show a first close, and the former a reopen, still recorded through this write. No scenario overlaps two closes, and none is owed: the library integration orders the two replies exactly, which a deployed lane cannot.

Evidence. `make -C core/storefront test`: 325 passed (unit and library integration), the
upsert option's cases in `test_published_payloads.py` among them; that file, rerun alone
after its kept-row case was given an accepted payload to keep, 10 passed. `make -C kit
test-capacity-publication`: 167 passed (unit and library integration), the existing cases
with no expectation changed. With `_repeat_close` no longer asking for the option, the
overlap case failed: the record turned `failed` with the late reply's error and time. `make
-C domains test-storefront` and `test-bare-metal` and `make -C
domains/apicredits/storefront test` (336 passed): every suite passed (unit and application
integration). `make lock` changed nothing; `make check-version-bumps CHANGE_BASE=dev` and
`make check-packaging` passed. `change-workflow run pre-commit
preserve-listing-close-retry-state --base dev` passed over tree `7be8c1e2b`, which differs
from the commit's by these notes and task marks alone.

Correction to 4b.6's end-to-end line: the two scenarios assert the storefront's action
report and the listing's status at a registry, and read no publication record. They show a
first close, and the former a reopen, reaching the registry; that the outcome is recorded is
proven by the library integration. None is added and none is owed.

Handoff. The kit's suite runs against the core wheel in `.dist`, which `make -C kit
test-capacity-publication` does not rebuild: after a change to `core/storefront`, run `make
dist-arkhai-core-storefront` first. Run together, the three storefront suites outlast a
ten-minute timeout, and the functional checks' `make test` took 72 minutes. The
fresh-context check read the guidance bearing on the diff, not every loaded document, and
found no break; its one overstatement is the correction above. This session likewise read
the guidance bearing on the section, not the whole of it.

## 5. Closeout

- [ ] 5.1 Comment hygiene: confirm it, changing no code: run `change-workflow check change-names preserve-listing-close-retry-state`, `change-workflow check task-references preserve-listing-close-retry-state` and `make check-comment-hygiene`, and read the comments and docstrings the change added in the five packages against "Comments describe the current system", the guard's docstring among them; anything to reword returns the change to implementation.
- [ ] 5.2 Import placement: confirm the imports the change added sit at module level, running `make check-local-imports CHANGE_BASE=dev`; one that should move returns the change to implementation.
- [ ] 5.3 Documentation compliance: confirm the delta states behaviour alone and the companions reasons, that `tools/request-replay/README.md`, `published-packages.md` and the documents 4a.3 names agree with the code, and that nothing names private evidence, a host or a real identifier.
- [ ] 5.4 Narrative compression: shorten this file's completed notes to final behaviour, material validation evidence, deferred work and permanent destinations, moving any rationale they hold into `design.md` first.
- [ ] 5.5 Roadmap currency: in the gap row of `docs/development/ROADMAP.md` owned by `kit-owned-storefront-shell`, on the API-credit storefront answering resume and close differently, state what still differs once the close is `RECORDED` with its 503; name the update in the design-promotion record.
- [ ] 5.6 Campaign index currency: in `openspec/changes/README.md`, set this change's row to its closeout state, keeping its note that `verify-reserved-delivery-before-service` waits on it; say in the `kit-owned-storefront-shell` row that the API-credit close's declaration and 503 have been taken, so its D13 is reverified against them; keep the unowned rows this change found: the API-credit storefront's untimed repair passes, the publication record that takes the last write, and those section 4a's review and build left. Run `make check-change-index`, and name the update in the design-promotion record.
- [ ] 5.7 Packaging: run `make check-packaging` and resolve every failure; run `make check-architecture-change CHANGE=preserve-listing-close-retry-state`.
- [ ] 5.8 End-to-end pipeline: record the run the latest passing validation gathered, its result, and what the scenarios and jobs named in 2.5, 3.5, 4.7, 4a.5 and 4b.6 showed, from that validation's record.
- [ ] 5.9 Promotion, completing the design-promotion record:
  - `openspec/specs/storefront-publication/spec.md`: the added "A repeated close changes nothing a completed close recorded" and the modified "Registries converge on each listing's local status", merged by the archive (D1, D2, D3, D7); after the merge, its evidence list names `test_listing_closure.py`, `test_published_payloads.py`, `test_repeated_close.py`, `test_exact_retries.py` and the replay rules for the repeated close (D4).
  - `openspec/specs/storefront-publication/architecture.md`, "Durable seller close": why the listing write recognises the repeat (D3), and why only a failure proven to precede the commit is answered as retryable (D7).
  - `openspec/specs/storefront-publication/architecture.md`, "Registry convergence": why a repeat sends only what a record says was missed, why a seller's close probes an unrecorded registry and records no failure for it, why a repeat never writes over a recorded success while a first close and a pass still take the last write, what repairs a registry on each storefront, what a new close and a pass do not reach, and that the API-credit storefront's passes have no deadline (D2).
  - `openspec/specs/marketplace-identity/architecture.md`, "Exact-retry resolution": why a `RECORDED` request never dispatches over a row not admitted as `RECORDED` (D5).
  - `openspec/specs/marketplace-identity/testing.md`: confirm its account of `test_exact_retries.py` still holds.
  - `tools/request-replay/README.md`, "Admission": confirm it, as 1.3 wrote it.
  - The documents 4a.3 names and `provisioning/compute/service/collections/README.md`: confirm them, as section 4a wrote them (D8).
  Neither `storefront-publication` nor `marketplace-identity` has an `index.md`, so no entry is written; D6 and the versions have no permanent destination. Run `make check-spec-index CHANGE=preserve-listing-close-retry-state`.
- [ ] 5.10 Guidance placement: read the guidance the change touches, the dependency-table edit of 4.6 and the `AGENTS.md` and `images.md` edits of 4a.3, against the layer rules, and run `make check-guidance`.
- [ ] 5.11 Documentation citations: run `make check-doc-citations CHANGE=preserve-listing-close-retry-state`, resolve every citation it reports, then `change-workflow openspec validate preserve-listing-close-retry-state --strict`.
- [ ] 5.12 Archival: archive with `change-workflow openspec archive preserve-listing-close-retry-state`, merging the `storefront-publication` delta, and validate the specifications strictly after it.
