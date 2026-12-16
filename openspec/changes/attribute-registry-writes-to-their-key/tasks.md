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

- [ ] 2.1 In `api_key_auth.py`, add a lookup of a key by its hash that does not filter
  revocation, in one query, beside `verify_api_key`, whose behaviour for its other
  callers (`_verify_bearer`) is unchanged; it returns the row or `None` and never logs
  the raw key or its hash. (D3.)
- [ ] 2.2 In `admission.py`, give `WriteAdmission` a `key` — the granting key's id and
  name as a small frozen value, never the row, the secret or the hash, `None` unless a
  write key granted the write — and have `admit_write` use 2.1's lookup to tell
  `unknown_key`, `revoked_key` and `read_scoped_key` apart and to name a revoked or
  read-scoped key. Every answer stays as it is: the signed 401
  `"Invalid or revoked API key"` for an unknown or a revoked key, the signed 403 for a
  read-scoped key, `admission_required` with its `accepts` for no grant, and an open
  gate ignoring any key. (D3, D7; MODIFIED requirement.)
- [ ] 2.3 Have `admit_write` record its judgement on the request's state before it
  returns or raises: admitted with its `granted_by`, `key` and `account` — the account
  whenever the core authenticated one, whatever granted the write — or refused with
  its reason (`unknown_key`, `revoked_key`, `read_scoped_key` or `no_grant`) and the
  revoked or read-scoped key it named. A request `admit_write` never judges records
  nothing. (D1, D2, D3.)
- [ ] 2.4 Add `core_registry/api/write_attribution.py`: the logger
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
- [ ] 2.5 In `listing_routes.py`, have `publish_listing` report its body's
  `listing_id`, when it is a non-empty string, through 2.4's helper before it calls
  `admit_write`. In `rfqs.py` and `rfq_routes.py`, have RFQ creation report the RFQ's
  id once `RfqService.create` has generated it and before its commit, through a
  reporter the route hands the service. Confirm that every write route still raises
  each of its refusals before its commit, so a 4xx line is a write refused before
  writing, as the triage found them (`listing_routes.py`, `publisher_routes.py`,
  `rfqs.py`). (D1, D4; ADDED requirement.)
- [ ] 2.6 In `main.py`, have the bootstrap seed log the seeded key's id and name, and
  move the seeding into a function a test can call over a migrated database, its
  behaviour otherwise unchanged; leave the mint and revoke lines of `api_key_auth.py`
  as they are. (D6.)
- [ ] 2.7 Extend `tests/integration/test_write_admission.py` at application integration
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
- [ ] 2.8 Bump `arkhai-core-registry` in `core/registry/pyproject.toml` from 0.9.0 to
  0.9.1 and run `make lock`, which rewrites each lock pinning it; verify
  `make check-version-bumps CHANGE_BASE=main` passes. (D9; `package-versions.md`, "A
  version changes when its contents change".)
- [ ] 2.9 Verify: `core/registry/tests/integration/test_write_admission.py` passes on
  SQLite and, where `ARKHAI_TEST_POSTGRES_URL` is set, on PostgreSQL (application
  integration), with the registry's existing integration suites, among them
  `test_api_keys.py`, `test_listings.py`, `test_publisher_rotation.py` and
  `test_rfqs.py`, passing unchanged; and `change-workflow run pre-commit
  attribute-registry-writes-to-their-key` reports no failure.
  End-to-end: `multi_registry` and `e2e_buyer_rfq` exercise gated writes at the lanes'
  `registry-b`, a write-key publication and account-granted RFQ writes, and show their
  answers unchanged; neither asserts a line, which is proven at application
  integration, and none is owed.

## 3. Tell the operator how to attribute a write to its key

Delivers the operator handbook's procedure for attributing a registry write to its
key, and its limits: D8, with the queries of D4, the refusal lines of D3, the retry of
D5 and the key lifecycle lines of D6. Touches `docs/operator-handbook.md` only.

- [ ] 3.1 Add the section `## Attributing a registry write to its key` to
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
- [ ] 3.2 Verify: run the section's two query pipelines as written over lines section
  2's tests emitted, saved to a file in place of `kubectl logs`, and confirm each
  selects the line it should; `make check-doc-citations
  CHANGE=attribute-registry-writes-to-their-key` passes; and `change-workflow run
  pre-commit attribute-registry-writes-to-their-key` reports no failure.
  End-to-end: none exercises it, and none is owed.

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
