# Tasks

## 1. Restore the agent skill link `main` lacks

Restores the link `engineering-guidance-intake` in `.codex/skills/`, whose absence fails the
workflow's skills check in every step's `run pre-commit` ("Found during design" in
`design.md`). Touches `.codex/skills/` only.

- [x] 1.1 Add the link `engineering-guidance-intake` in `.codex/skills/`, the relative symbolic link
  `../../.agents/skills/engineering-guidance-intake`, the same link `dev` holds (its
  blob is `0bde1603d18b00b6748977ce2a41fbf45eaac68a` on `dev`), beside the other
  `.codex/skills/` links; verify `git ls-files -s .codex/skills/`
  for that link shows mode `120000` with that blob. (Answers to: "Found during design".)
  Done: `git ls-files -s` shows `120000 0bde1603d18b00b6748977ce2a41fbf45eaac68a`, and
  the link resolves to the skill's `SKILL.md`.
- [x] 1.2 Verify: `make check-agent-skills` passes, and `change-workflow run pre-commit
  attribute-registry-writes-to-their-key` reports the skills check passing.
  End-to-end: none exercises it, and none is owed.
  Done: `make check-agent-skills` passes. The link lies outside the inert paths, so
  `run pre-commit` ran every hook of a functional commit: after-functional-change
  (the relock, no lock changed), pre-commit-functional (`make validate-local`:
  packaging and `make test`, every suite, passed in 833 s) and pre-commit, whose
  skills check now passes, with every other check passing too. End-to-end confirmed:
  none exercises it, and none is owed.

Notes: the change's index row is set `in implementation` with this section. The
fresh-context check found nothing in the diff; it noted that
`openspec/specs/market-change-workflow/README.md` on `main` still calls the committed
skills OpenSpec's, which `engineering-guidance-intake` already contradicted before
this change and `dev` no longer says, so the merge back settles it; left as it is.

## 2. Attribute every write the registry's rule judges in its logs

Delivers the `[WRITE]` line for every signed write `admit_write` judges, admitted or
refused, with the key that granted or was refused, and the bootstrap seed naming its
key: D1, D2, D3, D4, D5, D6 and D7, and the delta's requirements "Registry writes are
attributed to their grant in the registry's logs" (ADDED) and "Registry writes are
admitted by a fixed rule over write keys and authenticated accounts" (MODIFIED). Touches
`core/registry` only: `src/core_registry/api/admission.py`,
`src/core_registry/api/api_key_auth.py`, a new module
`src/core_registry/api/write_attribution.py`, `src/core_registry/main.py`,
`src/core_registry/api/listing_routes.py`, `src/core_registry/api/rfq_routes.py`,
`src/core_registry/rfqs.py`, `pyproject.toml` and the locks `make lock` rewrites, and
`tests/integration/test_write_admission.py`.

- [x] 2.1 In `api_key_auth.py`, add a lookup of a key by its hash that does not filter
  revocation, in one query, beside `verify_api_key`, whose behaviour for its other
  callers (`_verify_bearer`) is unchanged; it returns the row or `None` and never logs
  the raw key or its hash. (D3.)
  Done: `find_api_key`, one query on the hash with no revocation filter, returning the
  row or `None` and logging nothing. `verify_api_key` is now built on it, filtering a
  revoked row out of the same one query, so `_verify_bearer` behaves as it did
  (`test_api_keys.py` passes unchanged).
- [x] 2.2 In `admission.py`, give `WriteAdmission` a `key` — the granting key's id and
  name as a small frozen value, never the row, the secret or the hash, `None` unless a
  write key granted the write — and have `admit_write` use 2.1's lookup to tell
  `unknown_key`, `revoked_key` and `read_scoped_key` apart and to name a revoked or
  read-scoped key. Every answer stays as it is: the signed 401
  `"Invalid or revoked API key"` for an unknown or a revoked key, the signed 403 for a
  read-scoped key, `admission_required` with its `accepts` for no grant, and an open
  gate ignoring any key. (D3, D7; MODIFIED requirement.)
  Done: `WriteKey(id, name)`, frozen, and `WriteAdmission(granted_by, account, key)`,
  `key` defaulting to `None`. A revoked key is checked before its scope, so a revoked
  read-scoped key is still the 401 it was, which the new case
  `test_a_revoked_read_scoped_key_is_refused_as_a_revoked_key` pins. The answers are
  asserted unchanged by `test_write_admission.py`'s existing cases, whose answer
  assertions stand as they were beside the line assertions added, and by the new
  unknown-key case, which an unknown key's 401 in `test_api_keys.py` already covered
  (application integration). The rule's result itself is read by no test: D7 has the
  tests read the line, whose `granted_by` and `key` come from the `WriteAdmission`
  the rule returns and whose `account` from the admitted request.
- [x] 2.3 Have `admit_write` record its judgement on the request's state before it
  returns or raises: admitted with its `granted_by`, `key` and `account` — the account
  whenever the core authenticated one, whatever granted the write — or refused with
  its reason (`unknown_key`, `revoked_key`, `read_scoped_key` or `no_grant`) and the
  revoked or read-scoped key it named. A request `admit_write` never judges records
  nothing. (D1, D2, D3.)
  Done: a frozen `WriteJudgement` in `scope["state"]` under `JUDGEMENT_KEY`, read
  through `recorded_judgement`; besides the plan's fields it carries the request's
  operation, bound resource, principal (`principal_text`), request id and
  `exact_retry`, all from `Admitted`, so the middleware needs nothing else of the core.
  A refused line carries the authenticated account too: D4's `account` field is "the
  authenticated account" with no restriction to admitted writes, so a revoked key sent
  beside an account names both.
- [x] 2.4 Add `core_registry/api/write_attribution.py`: the logger
  `core_registry.writes`; the helper a route calls to report the target it addresses
  or created on the request's state (D7); and the middleware the registry adds to its
  FastAPI application in `main.py`, inside the admission core's wrapper, which writes
  one line for a request carrying a recorded judgement once the route has answered —
  `[WRITE]` and one JSON object with every field of D4's table, each present and
  `null` where it does not apply, `status` the status the route answered and 500 for
  a route that raised, `resource` the binding's resource unless a route reported its
  target, `exact_retry` from the admitted request — at INFO for `admitted` and
  `no_grant` and at WARNING for the three key refusals. No line carries a key's secret
  or hash. (D1, D4, D5; ADDED requirement.)
  Done: `WRITES_LOGGER`, `report_target` and the pure ASGI middleware
  `WriteAttribution`, added in `main.py` with `api.add_middleware`, so it sits inside
  Starlette's `ServerErrorMiddleware` and the core's wrapper: it reads the status from
  `http.response.start`, and an exception propagating out of the route is logged with
  500 and re-raised for the wrapper's signed 500. The judgement record lives in
  `admission.py`, which `write_attribution` imports; the reverse import would be a
  cycle. The message is `json.dumps` with its default separators, as D4's example.
- [x] 2.5 In `listing_routes.py`, have `publish_listing` report its body's
  `listing_id`, when it is a non-empty string, through 2.4's helper before it calls
  `admit_write`. In `rfqs.py` and `rfq_routes.py`, have RFQ creation report the RFQ's
  id once `RfqService.create` has generated it and before its commit, through a
  reporter the route hands the service. Confirm that every write route still raises
  each of its refusals before its commit, so a 4xx line is a write refused before
  writing, as the triage found them (`listing_routes.py`, `publisher_routes.py`,
  `rfqs.py`). (D1, D4; ADDED requirement.)
  Done: `publish_listing` reads `listing_id` and reports it before `admit_write`;
  `Rfqs.create` takes `on_created`, a no-op by default, called with the generated id
  before `add`, `flush` and `commit`, and `create_rfq` hands it `report_target`.
  Confirmed every write's refusals precede its commit: `listing_routes.py` (publish,
  update, delete), `publisher_routes.py` (rotation's early SQLite `commit()` ends a
  read-only transaction before the `BEGIN IMMEDIATE`, nothing written; retirement),
  `rfqs.py` (create, deadline move, close) and `rfq_responses.py` (respond, withdraw,
  dismiss and select through `_settle` and their own checks, and an introduction's
  end), which the triage did not list but which serves the RFQ writes too.
- [x] 2.6 In `main.py`, have the bootstrap seed log the seeded key's id and name, and
  move the seeding into a function a test can call over a migrated database, its
  behaviour otherwise unchanged; leave the mint and revoke lines of `api_key_auth.py`
  as they are. (D6.)
  Done: `seed_bootstrap_key(db, raw)`, logging `[BOOTSTRAP] seeded api_keys with the
  env-provided write key id=… name=…`; the lifespan calls it over a `SessionLocal()`
  session. Differs from the plan: the function sits in `api_key_auth.py` beside
  `mint_api_key`, which owns key storage and the private `_hash_key`, rather than in
  `main.py` (the fresh-context check's finding), so its lines now come from the logger
  `core_registry.api.api_key_auth`, as the mint and revoke lines do; their text is
  unchanged but for the id and name. The lifespan's local imports are gone: `main.py`
  imports `seed_bootstrap_key` and `SessionLocal` at its top, and nothing cycles,
  since `core_registry.api.routes` already imports `core_registry.db.database`.
- [x] 2.7 Extend `tests/integration/test_write_admission.py` at application integration
  through the typed client, the registry's fixtures and its captured log records of
  `core_registry.writes`, with one case per scenario of the ADDED requirement: a write
  key publishing a listing (201, `admitted`, `write_key`, the key's id and name, the
  body's listing id, no secret or hash in the line); a key-admitted update the route
  refuses (403, nothing stored); an admitted write whose route raises after admission
  (the signed 500, `status` 500); a refused publication naming its listing; an open
  registry ignoring a presented key (`open`, `key` `null`); an account closing an RFQ
  (`account` with the issuer and subject); an RFQ creation naming the RFQ it created;
  a revoked, an unknown and a read-scoped key, each answer unchanged and its line's
  reason and key as D3 gives them; a gated write presenting no grant (`no_grant` at
  INFO); a recorded retry of a completed publication writing no line; a re-run retry
  of a publisher rotation with `exact_retry` true; and the bootstrap seed's line,
  through 2.6's function. Extend "A key and an account are both valid"'s case so the
  rule's result carries the key's id and name. (ADDED and MODIFIED requirements.)
  Done (application integration, through the typed client; the `writes` fixture reads
  pytest's captured records of `core_registry.writes`). New cases: a write key
  publishing (the whole line, and neither the secret nor its SHA-256 in the message);
  a key-admitted update of `open_order`, another publisher's listing (403, its status
  still `open` and its updates still unset); a publication whose session fails at commit (500,
  through the `get_db` provider override, the conftest's own seam); a revoked key's
  refused publication naming its listing; an account closing its RFQ; an unknown key;
  a revoked read-scoped key;
  a recorded retry of a publication writing one line for two dispatches; a rotation
  retried with its request id and origin, logged `exact_retry` false then true; the
  bootstrap seed through `seed_bootstrap_key` over the migrated database, the one
  case below the application: startup seeds through `SessionLocal`, bound as the
  registry is imported to its configured database rather than the suite's, so driving
  the lifespan would not seed the suite's database (the module docstring says so). Extended
  cases: the open registry ignoring a key, the account-granted create (the whole line,
  `resource` the created RFQ), the revoked key beside an account (the whole line,
  WARNING), the read-scoped key, the gated publication with no grant (`no_grant`,
  INFO) and "A key and an account are both valid" (`write_key`, the key's id and
  name, the account). The 500 case shows the line of a route raising before its
  commit; a raise after RFQ creation's commit still naming the RFQ is not exercised.
- [x] 2.8 Bump `arkhai-core-registry` in `core/registry/pyproject.toml` from 0.9.0 to
  0.9.1 and run `make lock`, which rewrites each lock pinning it; verify
  `make check-version-bumps CHANGE_BASE=main` passes. (D9; `package-versions.md`, "A
  version changes when its contents change".)
  Done: 0.9.1; `make lock` rewrote `core/registry/uv.lock` and `core/buyer/uv.lock`,
  the one other lock pinning it; `make check-version-bumps CHANGE_BASE=main` passes.
- [x] 2.9 Verify: `core/registry/tests/integration/test_write_admission.py` passes on
  SQLite and, where `ARKHAI_TEST_POSTGRES_URL` is set, on PostgreSQL (application
  integration), with the registry's existing integration suites, among them
  `test_api_keys.py`, `test_listings.py`, `test_publisher_rotation.py` and
  `test_rfqs.py`, passing unchanged; and `change-workflow run pre-commit
  attribute-registry-writes-to-their-key` reports no failure.
  End-to-end: `multi_registry` and `e2e_buyer_rfq` exercise gated writes at the lanes'
  `registry-b`, a write-key publication and account-granted RFQ writes, and show their
  answers unchanged; neither asserts a line, which is proven at application
  integration, and none is owed.
  Done: `test_write_admission.py` passes on SQLite (35 cases) and on PostgreSQL (its
  35 `[postgresql]` cases, under the disposable server `make test-registry-postgres`
  starts where Docker runs), application integration. `change-workflow run
  pre-commit` ran every hook of a functional commit and passed: the relock, `make
  validate-local` (packaging, and `make test`, every suite, the registry's
  `test_api_keys.py`, `test_listings.py`, `test_publisher_rotation.py`, `test_rfqs.py`
  and `test_identity_publish.py` among them, unchanged and passing, in 712 s) and the
  pre-commit checks. `change-workflow run test-before` of the test file against the
  round's base fails as the file is collected, on its import of
  `core_registry.api.write_attribution`, which only the change adds: it shows the
  module is new, not each assertion failing. End-to-end confirmed: `multi_registry`
  and `e2e_buyer_rfq` run against `registry-b`, write-gated and seeded with the
  bootstrap key, so its startup now writes the seed's line and their gated writes
  write `[WRITE]` lines; neither asserts a line, and none is owed.

Notes: the fresh-context check found no departure from D1–D7 or the delta. Fixed
from it: the seeding moved to `api_key_auth.py` (2.6), `verify_api_key` built on
`find_api_key` (2.1), the 503 a rotation answers before writing named in
`write_attribution`'s docstring and left for section 3's handbook text, a revoked
read-scoped key case added, the update case asserting the status, a test name and a
test comment that narrated history or overstated, and 2.2's evidence note. Declined:
driving the lifespan for the bootstrap case (2.7's note says why); taking the ASGI
type aliases from `starlette.types` rather than `request_replay.asgi`, since the
registry declares `arkhai-request-replay` and not Starlette; and the order of
`listing_routes.py`'s imports, which was not sorted before and no check holds. The
check also noted that `versioning.md` gives new public API a minor bump while D9
settled a patch, so as not to meet `dev`'s 0.10 line: the design's decision, left as
it is. For closeout: the delta's scenario "A revoked key is presented" says the 401
is answered "as before", which reads as history once archived; 4.12's read of the
merged requirements should reword it, "the 401 an unknown key receives".

Handoff: the judgement record and its key in `scope["state"]` are `admission.py`'s
(`JUDGEMENT_KEY`, `recorded_judgement`), the target's `write_attribution.py`'s
(`TARGET_KEY`, `report_target`); `write_attribution` imports `admission`, never the
reverse. The `writes` fixture of `test_write_admission.py` parses captured lines and
is the way to assert one. Section 3's queries can be run over a log made by running
that file under pytest with `--log-file` and the registry's format.

## 3. Tell the operator how to attribute a write to its key

Delivers the operator handbook's procedure for attributing a registry write to its
key, and its limits: D8, with the queries of D4, the refusal lines of D3, the retry of
D5 and the key lifecycle lines of D6. Touches `docs/operator-handbook.md` only.

- [x] 3.1 Add the section `## Attributing a registry write to its key` to
  `docs/operator-handbook.md`, after "Registry account issuers" and before "RFQs on a
  registry", giving D8's four items: which key wrote listing L, from
  `GET /listings/{id}`'s `publication.request` principal and request id and the
  `[WRITE]` line with that pair, or by `resource` for every write and attempt; which
  writes key K made, by `key.id`, with what a 2xx, a 4xx and a 500 line mean and how a
  500 is resolved from state; revocation by `DELETE /admin/api-keys/{id}` and the
  `revoked_key` WARNING that follows, beside the mint and revoke lines and the
  bootstrap seed's; and the limits — the logs' retention under `kubectl logs` and the
  registry's `Recreate` upgrades, `LOG_LEVEL` at `info` or below, and a retry answered
  from its record leaving no line. Its queries are D4's `sed` and `jq` pipelines. (D8,
  D3, D4, D5, D6.)
  Done: the section, between "Registry account issuers" and "RFQs on a registry". It
  opens with the line's form, D4's example line and what an operator reads in each
  field, saves the container log once (`kubectl logs deploy/<registry deployment> -c
  registry`, or `docker compose logs --no-color registry`) and runs D8's four items
  over it, the listing read as the signed `GET /listings/{id}`, through the core
  `market listing show` where no domain replaces it; the field table itself is promoted to registry discovery's "Write
  admission" at closeout, which the section links. Two additions to D8's text, from
  the code: a 503 line, a rotation refused while the registry's authority is unset, is
  a write refused before writing (section 2's notes), and a 500 on a listing is
  resolved from `publication.request` or an entry of `updates`, since an update keeps
  its signed request there too, a deletion by the listing no longer being found, and a
  missing pair settling nothing once a later write has replaced the evidence. D4 gives
  no pipelines of its own, so the section's are written here: `sed -n` stripping the
  format's prefix up to `[WRITE] ` with `^[^[]*`, which no key name can cut short, as
  a greedy `^.*` could, then `jq -c`.
- [x] 3.2 Verify: run the section's two query pipelines as written over lines section
  2's tests emitted, saved to a file in place of `kubectl logs`, and confirm each
  selects the line it should; `make check-doc-citations
  CHANGE=attribute-registry-writes-to-their-key` passes; and `change-workflow run
  pre-commit attribute-registry-writes-to-their-key` reports no failure.
  End-to-end: none exercises it, and none is owed.
  Done: `test_write_admission.py`'s SQLite cases run under pytest with `--log-file`
  in the registry's format (`%(asctime)s - %(name)s - %(levelname)s - %(message)s`,
  dated as `basicConfig` dates it) gave 35 `[WRITE]` lines, saved as `registry.log`.
  The first pipeline, with the principal and `publish-1` of the write-key publication,
  selected that one line, naming its key; the second, with `<K>` 1, selected 8 lines,
  the number of lines naming key id 1 that a separate JSON parse of the file counted
  (each case's database numbers its keys from 1); the `resource` variant on
  `named-listing` selected the revoked key's refused publication. Rerun with the
  section as it now stands (the `^[^[]*` pattern), with the same results, and over a
  line carrying Compose's `registry-1  | ` prefix, which the pattern strips. `make
  check-doc-citations CHANGE=attribute-registry-writes-to-their-key` passes, and
  `change-workflow run pre-commit`, the handbook and the task list being inert paths,
  ran its pre-commit checks alone and passed. End-to-end confirmed: none exercises it,
  and none is owed.

Notes: the fresh-context check found the text public and accurate to the code but
for what follows, and the D3–D6 and D8 content present; placement it raised, as
below. Fixed from it: 3.2's note, which named
results it did not record; the listing read, now `market listing show`; `updates`
holding the latest update of each field; a 500's resolution for a deletion, a
superseded write, and responses through `GET /admin/rfqs/{rfq_id}`; the logs'
retention under the kubelet's rotation and under Compose; the `sed` pattern, which a
key name holding the format's own separators could cut short; revocation's effect
only while the write gate is on, and a recorded retry with a since-revoked key still
answered; "request ID" and "authenticated account" as registry discovery writes them;
the chart's `config.logLevel` beside `LOG_LEVEL`; and the handbook's `deploy/<…>`
form. Left for closeout: the check noted that the field glosses and what each status
means describe the line, which 4.9 promotes to registry discovery's "Write admission";
D8 gives the handbook the statuses' meaning, and 4.4's narrative compression and 4.9
judge how much description the section keeps once that section holds the table, and
the link to "Write admission" supports the line's form only once it does. The kubelet's
log rotation is stated from Kubernetes' documented behaviour, not observed here.
A second fresh-context check, after those fixes, found the core `market listing show`
replaced by the VMs and API-credits buyers' own `listing` commands, which print no
evidence, and the publisher read signed too; fixed by naming the signed reads and the
core command only where no domain replaces it, by the response's and a retirement's
resource forms, an introduction's end settled by its own repeat, a placeholder for
the Compose service, which differs between stacks, and "every judged write". It
raised the same placement question, left for closeout as above.

Round fix (15 F1): a 2xx line is a write that took effect now or before. Four routes
answer a write already applied as applied with a 2xx that writes nothing: a publisher
rotation repeated with its nonce, a retirement of a retired rotation, a selection of a
selected response, and an end of an ended introduction, whether or not as an exact
retry. The key is outside the signature, so such a request's line names the key it
presented. Qualified in D1, D4's `status` row and D8 item 2, the delta's ADDED
requirement and its new scenario "A retry answered as applied names the key it
presented", the proposal's D1 promotion note, `write_attribution.py`'s docstring
(section 2), and the handbook section's item 2 and retry paragraph, which now say how to find
the applying line: a selection's from its consent record; a rotation's and a
retirement's at or after the rotation read's `applied_at` and `retired_at`, none for a
retirement of a rotation with no overlap; and an introduction's end's at or after its
`payloads_deleted_at`, none when its retention, the operator's deletion or a restore's
redaction ended it. Added
`test_a_re_run_retry_answered_as_applied_names_the_key_it_presented` (application
integration, through the typed client): a rotation applied with one write key and
retried exactly with another stores one rotation and logs both lines `admitted` 200,
the second `exact_retry` true and naming the second key. No field was added (the
owner's choice of option A). The test pins behaviour the commit before already had,
so it passes there by design and `test-before` was not run. Evidence:
`test_write_admission.py` and `test_publisher_rotation.py` pass on SQLite (42 cases;
their PostgreSQL cases run in `make test`'s `test-registry-postgres`, below). The
fresh-context check confirmed the four routes are exactly the re-run write routes and
that no other write answers a repeat 2xx without writing; fixed from it: the
retirement and introduction-end applying lines (a no-overlap rotation, and an
introduction ended by its retention, deletion or redaction), "an end of an ended
introduction" for "an introduction's end repeated", the UTC and "at or just after" of
the timestamps, the test's `event` and `granted_by`, and wrapping.
`change-workflow run pre-commit` ran every hook of a functional commit and passed:
`after-functional-change ... passed, exit 0` (no lock changed), `pre-commit-functional
... passed, exit 0` (`make validate-local`: packaging, and `make test`, every suite,
the registry's PostgreSQL suite among them, in 718 s), and `pre-commit ... passed,
exit 0`.

Pre-closeout fix (22 F1): the earliest 2xx line need not be the applying write's. A
line is written once its route has answered, not at its commit, so a request
presenting another key between the two can log first, and a process stopped between
them, or a log rotated since, leaves the applying write no line. D1, D8 item 2, the
proposal's D1 promotion note and the handbook section's item 2 now give the log's
lines as candidates for the applying line, naming the applying key only when the
applying write left a line and no line naming another key was logged just after it,
and otherwise each candidate's key as one the principal presented. Text only, no
test: nothing now claims an ordering for one to pin. The delta and
`write_attribution.py`'s docstring already said only "not necessarily the key that
applied it", and are unchanged. No field was added (the owner took option A again).
Evidence: `change-workflow run pre-commit`, the documentation paths' hooks alone,
`pre-commit ... passed, exit 0` (`openspec validate --strict` and
`make check-repository`'s checks among them).

## 4. Closeout

The closeout task works through the parts of the workflow guidance's section
"Closeout", in its order, with this repository's own parts where
[`openspec/README.md`, "This repository's closeout parts"](../../README.md#this-repositorys-closeout-parts)
places them, archival last. It changes only inert paths, the change's records and the
archive's own writes; a part that would change any other path returns the change to
implementation.

- [ ] 4.1 Comment hygiene: run `make check-comment-hygiene` over the change's diff and
  confirm the comments and docstrings it added in `core/registry` describe the code as
  it is, naming no task, section or change.
- [ ] 4.2 Import placement: confirm every import the change added in `core/registry`
  sits at its module's top, unless the module records why not.
- [ ] 4.3 Documentation compliance: confirm the operator handbook's new section and the
  change's documents follow the guidance they fall under, and are as public as the
  code (`repository-content.md`).
- [ ] 4.4 Narrative compression: compress `design.md` and the handbook section where
  they narrate rather than describe.
- [ ] 4.5 Roadmap currency: confirm `docs/development/ROADMAP.md` names no goal or gap
  this change serves or closes — it serves the index's "Lesser goal — Registry
  productionization" — and change nothing there.
- [ ] 4.6 Campaign index currency: update the change's row in
  `openspec/changes/README.md`, under "Lesser goal — Registry productionization", to
  state what it promoted and where, and the conflicts the merge back into `dev` should
  expect (D9): the registry's `pyproject.toml` version line, where `dev`'s 0.10.1 is
  kept, the `arkhai-core-registry` entries of the locks pinning it, and the index and
  roadmap rows. Keep the durable record of the admitting key named as open for
  `bind-registry-write-keys-to-principals`' design on `dev` (Q1). Run `make
  check-change-index`.
- [ ] 4.7 Packaging: run `make check-packaging` and resolve every failure it reports;
  run `make check-architecture-change CHANGE=attribute-registry-writes-to-their-key`;
  and run `make check-agent-skills`, since section 1 touched `.codex/`.
- [ ] 4.8 End-to-end pipeline: record the pipeline run the latest passing validation
  gathered, its result, and the scenarios exercising the change, `multi_registry` and
  `e2e_buyer_rfq`, from that validation's record; dispatch no run.
- [ ] 4.9 Promotion: write the knowledge `proposal.md`'s "Knowledge to promote" names
  into its destinations. In `openspec/specs/registry-discovery/architecture.md`,
  "Write admission": the line written once the route has answered from the rule's
  recorded judgement (D1), every grant logged (D2), the refusal reasons and levels with
  the answer unchanged (D3), the logger, tag and field table (D4), recorded retries
  writing no line and the stated limit of a recorded retry's unjudged key (D5), and
  `WriteAdmission(granted_by, account, key)` (D7). Confirm
  `docs/operator-handbook.md`, "Attributing a registry write to its key", holds D8 and
  the handbook's part of D3, D4 and D6. Add to the `## Evidence` list of
  `openspec/specs/registry-discovery/spec.md` the attribution line's evidence,
  `core/registry/tests/integration/test_write_admission.py`. D9 and D10 have no
  permanent destination. Fill in the change's design-promotion record, and run `make
  check-spec-index CHANGE=attribute-registry-writes-to-their-key`.
- [ ] 4.10 Guidance placement: confirm nothing the change wrote belongs in a guidance
  layer it did not reach, and run `make check-guidance`.
- [ ] 4.11 Documentation citations: run `make check-doc-citations
  CHANGE=attribute-registry-writes-to-their-key` and resolve every citation it
  reports.
- [ ] 4.12 Archival: run `change-workflow openspec archive
  attribute-registry-writes-to-their-key -y`, merging the delta's ADDED and MODIFIED
  requirements into `openspec/specs/registry-discovery/spec.md`, and correct any link
  it reports; then read the merged requirements against the code the change shipped
  and fix text behind it there.
