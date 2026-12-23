# Tasks

Sections 1–10 are replanned against the reviewed design (D1–D19), the order a first grant is
judged in, its prerequisite, the never-used approval's lapse and the switched-off refusal among
it; no task of an earlier plan had been started.

The service is the compute family's composition
`domains/compute/storefront-connection-service` (distribution
`arkhai-compute-storefront-connection-service`, import
`compute_storefront_connection_service`): an executable, because its last path word is
`service`, scoped to the compute family it serves, as `package-layers.md`, "Kind", reads the
path. Every value in a test, vector or example is synthetic, and no section performs a live
account, payment, registry or credential operation (D15). No task creates a key for use outside
a test, publishes a package, deploys, releases or lands anything: each is the owner's separate
decision.

Sections 1–1b depend on nothing outside this repository, and sections 2–7 on nothing but them.
Sections 8, 9 and 9a each start only once the publications they consume are reviewed, and each
opens with an alignment task that stops for design on any difference (D6, D13).

In every section, "both engines" is SQLite and PostgreSQL, time is read from the process's one
time source and stepped in tests, and "the service delta" and "the identity delta" are this
change's `storefront-connection-service` and `marketplace-identity` specifications.

## 1. The consent and paid-grant wire's forms in the identity kit

Delivers the one definition of every body, answer, record and digest the account service and
this service exchange (D1, D2, D3, D17, D19). Identity delta: "The account service's
storefront-connection consent request binds whole identities", "The account service serves seven
named operations with defined retries and refusals", "The consent record and the transfers are
signed by separate, purpose-bound keys", "The account service answers one signed consent-state
read", "The connection service ends a connection by one withdrawal with its cause", "A key
fingerprint is computed for display and authorizes nothing". Touches `kit/identity` only.

- [x] 1.1 In `kit/identity/src/market_identity/storefront_connection_consent.py`, write the
  typed details with their one spelling (sorted unique registries, one `registry-write` each,
  then `payments`, permissions in D2's order, `retained`), the details digest over
  `canonical_json`, the permission digest, the client-key digest, and one fingerprint function
  for a principal and a client key over `frame_fields` (D1, D19). Verify with unit tests: an
  unsorted or repeated registry, an undefined member, an empty permission list and a
  fingerprint in place of an identity are each refused; two details differing only in
  `retained` have different digests; and the digest and fingerprint D19 states are reproduced.
- [x] 1.2 In the same module, write the request and answer forms of the seven operations as
  D1's table gives them, the consent answer, the state read, the binding, the delivery, the
  fence, the custody status, and the readiness relay's envelope carrying the payments service's
  answer as opaque bytes; the roles `connection-service` and `connection-delivery`; each
  operation's name, path, resource and exact-retry kind; and the refusal codes each operation has,
  with their HTTP status and what D1 lets the caller take from each: `attempt_pending`,
  `delivery_unresolved` and `storefront_connections_off` non-final, and `issuance_unresolved`
  proving nothing and carrying no cause. Verify with unit tests: every form refuses an undefined or
  missing member; `key_id`, `cause` and `first_acknowledgement` are present exactly when D1 and
  D2 say; `withdraw` alone is `RECORDED`; the three non-final codes are on `RERUN` operations
  only, `storefront_connections_off` on the consent request and the grant alone; and no form of
  an answer has a member for a secret.
- [x] 1.3 In the same module, sign and verify the consent record as D1's compact JWS under a
  pinned consent signer, comparing its details whole with the request's, its audience and its
  exclusive 600-second end. Verify with unit tests: a record differing in any one member,
  addressed to another audience, of another `typ`, or signed by a login issuer key or the
  transfer signer is refused.
  Notes of section 1. Evidence for 1.1–1.3: `test_storefront_connection_consent.py`, 75 tests,
  unit, passed, inside the identity kit's suite of 797 passed (unit and library integration);
  `make check-architecture` passed. Run against the earlier commit the file fails at
  collection, the module being new, which shows only that. The consent record's fixture,
  `fixtures/storefront_connection_consent/build_consent_record`, shares the signing function's
  framing; 1a adds `vectors.json` beside it.

  Forms the kit fixes where D1–D3 and D17 give none; each is provisional until the round's
  review, and none adds an authority or an operation:
  - `slow_down` is HTTP 400, as RFC 8628's error is; D1 gives it no status.
  - A refusal's whole body is `{code}`. The profile's own refusals carry other members and are
    not this form.
  - An identifier is a bounded token (the kit's request-identifier alphabet, 128 characters),
    since a connection or an attempt travels as a signed resource and in a path.
  - In the state read `standing`, `record` and `approval.valid_until` are null together until
    an approval. An `expired` approval may carry them or not, D1 and D17 not saying which state
    an approval that was given and has ended reads as.
  - A consent request's repeat after a decision answers the state read's form.
  - A window ends exactly 600 seconds after its start.
  - `connection_not_found` is marked as proving nothing by itself (D1).
  - A standing record that is `active` omits `cause`, never writing it `null`, where other
    members without a value are written `null`.

  A final review found the four delivery-route refusals marked as proving something, against
  D2 items 5 and 6; they now prove nothing, and no refusal of a delivery route is evidence of
  an attempt's state. Tests were added for each operation's method, path, resource, retry kind
  and refusals, and for undefined and missing members of nested forms. The file then holds 85
  tests, unit, passed; the figures above are of the runs before these edits.

  Evidence for 1.4: the whole unchanged pre-commit passed against `origin/dev`, with GNU Make
  4.4.1 and the Buildx plugin, on exactly the tree committed as section 1, the final review's
  edits included. A first run had failed in six script tests, three of `make` printing its
  directory under a parent make on GNU Make 4.3, which failed the same way at the commit before
  this section, and three needing BuildKit with no `docker buildx`; its record is kept.

- [x] 1.4 Verify the section: 1.1–1.3's suites pass (unit), and `change-workflow run pre-commit
  serve-storefront-connections` reports no failure.
  End-to-end: none; no lane runs the account service's consent, and none is owed (D15).

## 1a. The wire's producer vectors, replayed by the kit

Delivers the synthetic vectors a service implements its side against (D1–D3, D13, D16–D19).
Identity delta: every ADDED requirement; beyond section 1's, "The account service commits a
consent request only within its bound", "A pending consent answers its first user code again and
issues no device code", "The account service mints a restricted paid grant once per attempt,
bound to the exact grant", "The account service judges a first grant in one order", "A never-used
paid approval lapses at its instant", "A paid grant's prerequisite is resolved apart from the
attempt", "The account service states an attempt's key state only from
authority", "The account service delivers the paid key in a request to one fixed peer", "A
possibly delivered key is revoked only on authoritative evidence", "The account service orders
acknowledgement reports against a withdrawal", the verbatim readiness relay, and "A switched-off
account service still ends the connections it holds". A vector shows what the account service
owes; it claims no implementation. Touches `kit/identity` only.

- [x] 1a.1 Write
  `kit/identity/src/market_identity/fixtures/storefront_connection_consent/vectors.json`, as
  `fixtures/account_service/vectors.json` is written, with well-known development keys marked
  as such. It holds the message vectors: each operation's signed request and answer, the
  delivery, fence and status, the record, the digests and fingerprints, and each refused form,
  signer, role and audience. No vector signs or verifies a payments message (D16). Verify with
  unit tests in `kit/identity/tests/unit/` that verify every accepted signature and refuse
  every refused case for the reason it names.
- [x] 1a.2 Add the sequence vectors, each stating the prior state, the instants, the messages in
  order, and the answer and state after each. They cover, by requirement of the identity
  delta: a pending consent repeated, another caller or body, a decided consent repeated, and a
  request past its 600-second commit bound; a delivery repeated, resent only
  on a confirmed `awaiting`, and overtaking its mint answer; the fence winning, losing and
  repeated; revocation only on `fenced`, `withdrawn` or a withdrawal, with silence clearing
  nothing; a lost receipt reconciled by a status read; a confirmed revocation of the exact key
  ending the reads and fences for that key alone; each step of D17's report order, a late
  `installed`, and a report repeated after an end; each withdrawal cause; the readiness relay
  and its refusal; and what is served while switched off, a consent request refused
  `503 storefront_connections_off` with nothing recorded. Verify with unit tests that parse
  every message by section 1's forms, verify its signature, hold one attempt's binding equal
  across its sequence, and admit only refusal codes the operation has. Confirm by
  reading, and list in the section's handoff, the vector showing each scenario of the identity
  delta's ADDED requirements that a message can show; no test reads the change's documents.
- [x] 1a.3 Add the grant's sequence vectors in the same form: every row of D2's "The vector cases",
  each stating the whole prior state (the consent, the standing record and what ended it, both
  bounds, the switch, the paid gate, the connection's other attempts, the account's holds, the
  prerequisite), each answer in order, the attempt's record and key state, the standing
  record and the holds afterwards, and the number of calls for the paid key. Beside them, a mint repeated, and the key
  state of an unrecorded attempt and of a paid call of unknown outcome. Verify with unit tests
  that evaluate each stated prior state in D2's order, in the test's own code and not in the kit,
  and find the vector's answer, record and paid calls; that a set listed in the test names every
  case, so a dropped one fails; that no refused case has a paid call; and that a case where a hold
  is cleared states the evidence for that hold.
- [x] 1a.4 Prove the kit stands alone: from its built wheel, installed with only its declared
  dependencies in an empty environment, load the vectors as package data and replay them.
  Verify with an integration test in `kit/identity/tests/integration/`, and `make
  check-architecture` finding no new dependency in the kit's allowlist.
- [x] 1a.5 Verify the section: 1a.1–1a.4's suites pass (unit; library integration), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure. The vectors
  are called a reviewed publication only once this round's implementation review is triaged and
  the round advances (D13, D16).
  End-to-end: none, and none is owed (D15).

  Notes of section 1a. Evidence for 1a.1–1a.4: `test_storefront_connection_vectors.py` (unit,
  203 tests) and `test_wheel_vectors.py` (library integration, 1 test) passed with the 85 of
  section 1's file, and `make check-architecture` passed. The vectors and their tests are new
  files, so there is no earlier behaviour for them to fail against. The wheel test builds the
  kit and injected time, installs them with their declared dependencies into an empty
  environment, and replays every signed vector with the unit tests' own replay module,
  `tests/unit/connection_vector_replay.py`; the grant order is judged by the unit test alone,
  the kit implementing no authority.

  The vector showing each scenario of the identity delta's ADDED requirements that a message
  can show, by the names in `vectors.json` (R a refused message, C a consent record, S a
  sequence, G a grant case):
  - Whole identities: another spelling, R `unsorted_registries`, `repeated_registry`,
    `undefined_detail_member`; a retained permission changed, C `another_retained_permission`;
    a fingerprint for an identity, R `fingerprint_for_principal`.
  - Seven operations: S `lost_receipt_reconciled_by_a_status_read` (a report before proof),
    `report_for_a_connection_issued_no_key`, `report_while_the_mint_outcome_is_unknown`,
    `provider_refuses_the_paid_key`.
  - Commit bound: S `consent_request_past_its_commit_bound`.
  - Pending consent: S `pending_consent_repeated`, `pending_consent_named_with_another_body`,
    the three `*_consent_repeated`; R `consent_request_wrong_signer`.
  - Signing keys: C `wider_details`, `signed_by_login_issuer`, `signed_by_transfer_signer`;
    R `storefront-connection.deliver_wrong_signer`.
  - State read: S `seller_withdrawal_is_read`, `pending_consent_read_too_soon`.
  - Withdrawal: S `withdrawal_failed`; R `sellers_cause`.
  - Mint once: G `mint_repeated`, `window_ended_connection_closed`,
    `approval_and_window_ended_account_held` and `explicit_end_before_any_lapse` (bounds, each
    repeated), `gate_shut_then_opened` (a refusal repeated), `another_attempt_unknown`.
  - One order: G `switched_off_then_on`, `explicit_end_before_any_lapse`,
    `approval_and_window_ended_account_held`, `gate_shut_then_opened`,
    `held_through_another_connection_gate_shut`, `gate_shut_after_the_prerequisite_is_held`,
    `another_attempt_outstanding` (several refusals at once);
    `approval_and_window_ended_account_held` shows the ended approval at a shut gate.
  - Lapse: G `eligible_lapse_recorded_window_ended_account_held`,
    `explicit_lapsed_end_before_the_approval_ends`,
    `explicit_end_after_the_approval_before_the_lapse_is_recorded`,
    `explicit_end_after_the_lapse_is_recorded`, `approval_not_eligible_then_explicitly_ended`.
  - Prerequisite: G `prerequisite_fails`, `prerequisite_unknown`, the two
    `prerequisite_settled_*`, the two `repeat_and_read_while_*`,
    `unknown_prerequisite_holds_another_connection`,
    `withdrawn_while_the_prerequisite_is_unknown`, `withdrawn_prerequisite_found_issued`.
  - Key state: G `key_state_of_an_unrecorded_attempt`, `paid_call_of_unknown_outcome`.
  - Delivery: S `delivery_repeated_exactly`, `delivery_resent_only_on_awaiting`,
    `delivery_overtakes_the_mint_answer`.
  - Revocation: S `fence_wins_over_a_late_delivery`,
    `lost_receipt_reconciled_by_a_status_read`, `fence_loses_to_a_sealed_delivery`,
    `confirmed_revocation_ends_the_reads_for_that_key_alone`,
    `silence_revokes_and_clears_nothing`, `fence_of_an_acknowledged_attempt`.
  - Reports: S `withdrawal_before_the_verified_report`,
    `verified_report_retires_the_replaced_connection`,
    `report_after_an_end_with_delivery_unproven`, `reports_record_forward_only`,
    `report_repeated_after_an_end`, `no_report_ends_nothing`.
  - Relay: S `readiness_relayed_verbatim`, `readiness_without_a_payments_answer`.
  - Switched off: S `seller_withdraws_while_switched_off`,
    `switched_off_refuses_a_consent_request`, `switched_off_still_ends_what_it_holds`;
    G `switched_off_then_on`.
  - Fingerprint: the `digests` of the vector file.
  Not shown by a message: another account approving a replacement, a delivery addressed
  elsewhere, the typed group, and two identities sharing a fingerprint.

  Readings the vectors take beyond what is stated, each marked `provisional` in the file and
  provisional until the round's review:
  - `slow_down` is HTTP 400.
  - The account's paid issuance stays held from the paid call until the delivery is settled, the
    interval before the send mark included (G `minted_key_not_yet_marked_holds_the_account`,
    `mint_repeated`, `held_then_cleared_then_minted`, `switched_off_then_on`,
    `recorded_attempt_under_another_binding`).
  - A lapsed standing record reads `revoking` while the retained key's revocation is
    unconfirmed (G `eligible_lapse_with_the_retained_key_still_to_revoke`).
  Where nothing states whether the account is held while a retained key's revocation is
  unconfirmed, the step gives no holds and the case says so under `unstated`. After a `fenced`
  or `withdrawn` status no vector gives a standing record a cause, and no vector shows a
  prerequisite issued that could not be sealed, neither being stated.

  1a.5 evidence: `change-workflow run pre-commit serve-storefront-connections --base
  origin/dev` passed on the tree committed as section 1a, the worktree holding that tree before
  and after: the packaging check and every suite, the kit's unit and library integration suites
  among them, and the scoped documentation citation check.

  Fresh-context review of section 1a: its findings on the vectors and their tests (inconsistent
  prior states, unmarked provisional readings, missing cases and weak assertions) were fixed,
  and its recheck found only gaps in the scenario list above, since filled. The last edit of
  that round, the paid gate shut in `approval_and_window_ended_account_held`, was checked by
  the tests and not reread by the reviewer; a later reading found it in D2's order, both grants
  answering `410 consent_lapsed` with no paid call and the other connection's hold kept. A limit
  of the grant tests: they require `after` on every message step and on no event step, so what an
  event changes is checked through a later step's answer or `after`, or through the event's own
  `after` where the case states one.

## 1b. The identity kit's version and its exact pins

Delivers the kit's new minor version, which its new public forms owe (`versioning.md`,
"Semantic versioning"), and every package that pins it exactly moved with it. Mechanical and
wide: twenty-five `pyproject.toml` files outside the kit pin `arkhai-kit-identity==0.9.0`.

- [x] 1b.1 Move `kit/identity/pyproject.toml` to 0.10.0, and every exact pin found by searching
  the tracked `pyproject.toml` files for `arkhai-kit-identity==`; bump each package whose
  metadata that changes by one patch, and run `make lock`. Change no code. Verify: the search
  finds no pin of 0.9.0, `make check-version-bumps` and `make check-locks` pass, and `make
  check-packaging` passes.
- [x] 1b.2 Verify the section: every suite passes on the relocked tree through the functional
  checks `change-workflow run pre-commit serve-storefront-connections` runs.
  End-to-end: none adds evidence for the wire; the existing lanes show the repinned packages
  still work together, and no new scenario is owed (D15).

  Notes of section 1b. The kit is at 0.10.0 and its twenty-five exact pins moved with it. Exact
  pins close further over the bumped packages: thirty packages take one patch bump each, among
  them `kit/capacity-publication`, `kit/delivery-apprise`, `kit/arkhai-payments`, `kit/config`
  and `kit/contact-exchange`, which pin no identity kit themselves. Only version and pin lines
  of `pyproject.toml` files changed, then `make lock` rewrote 56 `uv.lock` files. In them the
  repository's own versions and pins moved, and one third-party dependency marker in
  `domains/vms/storefront/uv.lock` was restated: `terminado` on `ptyprocess` lost
  `os_name != 'nt'`, which every environment that lock supports satisfies.

  1b.1 evidence: the search finds no pin of 0.9.0; `make check-version-bumps
  CHANGE_BASE=origin/dev`, `make check-locks` and `make check-packaging` passed.

  1b.2 evidence: `change-workflow run pre-commit serve-storefront-connections --base
  origin/dev` passed on the relocked tree committed as section 1b, the packaging check and
  `make test` among its steps. No test failed; some were skipped, and a skipped test is no
  evidence. The default registry pass skipped 373 and the default introduction custody pass 116
  that need PostgreSQL; `make test`'s PostgreSQL pass ran 373 and 116 and they passed. Skipped
  and not run elsewhere in that run, for reasons its log does not print: 19 in the compute
  IaC suite, 15 in the VM IaC suite, 15 in the grant admission plugin's, and one each
  in the VM storefront's, the end-to-end package's own, and the scripts'. No end-to-end lane,
  Helm release or hosted service ran.
  Outside the plan and left as it is: `core/storefront-client/README.md` names an identity kit
  pin, 0.6.0, that was already stale.

  Return to design after the round's review and the owner's notes, both of the commit of section
  1b's record; the validation of that commit passed. Sections 1–1b and their evidence stand. The
  vectors are not a reviewed publication, and no later section starts. A fresh design review,
  planning and one correction round follow, with full checks, the owner's reading and an
  implementation review. The dispositions are delegated technical decisions, no new owner
  quotes.

  For design:
  - `slow_down` is HTTP 400, distinct from the consent-request cap.
  - The account's paid issuance is held continuously from the recording of an attempt. The hold
    for a possibly delivered paid key clears only on a verified `acknowledged` status bound to
    it, or a confirmed revocation of the exact key. A verified `sealed` status settles no hold
    and does not end status reads, which send, mint and renew nothing. Each independent hold
    stands on its own proof, the never-issued and definitively never-sent cases among them,
    whose proofs design states.
  - A lapsed standing record reads `revoking`, cause `lapsed`, until revocation is confirmed,
    then `ended`. An ordinarily known retained key awaiting revocation holds the whole account
    by itself in no case; its revocation and standing obligations stand. A prerequisite of
    unknown outcome found issued after a withdrawal keeps its hold until that exact key's
    revocation is confirmed, as the identity delta states.
  - After a given approval ends, a read states `expired` with the consent record and standing
    record kept. D2's lapse of a never-used paid approval stays exactly as defined; nothing
    else changes the standing record at expiry, and nothing is minted again.
  - State the identifier alphabet and length, the `{code}`-only refusal body and the omitted
    `cause` as the vectors have them; drop provisional markers only once each is settled.
  - D17 stands: a verified status bound to the exact attempt stating `fenced` or `withdrawn`
    for an unacknowledged connection makes the account service revoke the exact key and close
    the standing record, `ended` only once every owed revocation is confirmed. A cause already
    recorded is kept; otherwise `failed`, never a seller withdrawal or a lapse inferred from
    status, silence or its clock. The connection service still sends its durable withdrawal
    with the actual cause, reconciled idempotently.
  - A conflict to settle there: if the status is read before that withdrawal, the first
    recorded cause is `failed`, so a disconnect or a window lapse, which also fence or withdraw
    an attempt, is never recorded as `disconnected` or `lapsed`, against D17's service-stated
    cause. Only the lapse states that a later end changes no cause; design states that rule
    generally or orders the two. D10 and the service delta also end a connection as
    `disconnected` on any standing cause but `replaced`, which would mislabel a failure where
    the account service asked for the fence and the connection here was still live.
  - The account service checks both approval bounds on its own clock; the connection service
    requires the verified record and checks the conservative end as specified, with no new
    leeway.
  - `withdrawn` requires the key id. A retained permission that is also delivered is refused
    `malformed_request`.
  - D3: a separately qualified evidence port with an explicit test double, the time capability
    unchanged. At every paid readiness use it requires a reviewed producer accuracy bound valid
    throughout the signed lifetime and fresh trusted evidence of local uncertainty, with strict
    conservative expiry, no leeway, no probe taken as proof, no numeric assumption, no new wire
    field and no extension by the relay, and fails closed when evidence is missing or
    contradicted. A storefront's checks stay its own; introductions connections are
    unaffected. No new lifecycle authority.

  For the correction round, with no code changed before the design is reviewed:
  - Delivery and fence refusals prove nothing, stated per operation.
  - A vector for every declared operation and refusal pair, and introductions and replacement
    consent requests and records, with a coverage test.
  - Replay and require the after-states of event and message steps; pin request paths and the
    set of cases; verify every embedded consent record against its signer and connection; keep
    the prerequisite's hold in the vector and the test's model.
  - A helper comparing an attempt's complete binding; a deterministic committed generator of the
    signed vectors from synthetic development fixtures, with a reproduction test.
  - `--refresh` in the wheel test; name the checks in the docstring citing the design's case
    numbers; remove the stale version from `core/storefront-client/README.md`.

## 2. The service package, its configuration, database and credential files

Delivers the executable, its settings and pins, its database with a forward-only migration chain
run at startup, and its credential and keyset files (D11, D14, D18, D19). Identity delta: MODIFIED
"A signing service reads its credential from a file its configuration names". Service delta:
"Each signer is pinned for its one use". Touches `domains/compute/storefront-connection-service`,
the build and package declarations, and the locks.

- [ ] 2.1 Create the project — `pyproject.toml`, `src/compute_storefront_connection_service/`,
  `tests/unit/`, `tests/integration/`, `Dockerfile`, `Makefile` — modelled on
  `domains/apicredits/service`, depending on `kit/identity`, `kit/authenticated-requests`,
  `kit/schema-migrations`, `tools/request-replay`, `tools/injected-time` and
  `tools/keyset-aead`. Add it to the wheel, image and test targets of `domains/Makefile` and the
  root `Makefile`, to the declarations `make check-packaging` names, and to the locks (`make
  lock`). Verify `make check-architecture` reads it as a compute executable with no override
  row, and `make check-packaging` passes.
- [ ] 2.2 Settings over the profile loader (`service-configuration.md`): the service's
  principal and `credential_file`; the keyset file; the consent signer, transfer signer and
  payments signer pins, the account service's one endpoint and trust anchor; each issuable
  registry's name, origin, authority and principal; the seller-services document and its pins;
  the pending caps per principal and globally, and the start rate; the clock tolerance; the
  duty's interval and backoff; replay retention, 24 hours by default; and the one off switch.
  Startup refuses an unreadable credential or keyset file, a credential of another principal,
  two of the three pinned signers or one of them and its own principal being one key, and an
  incomplete or repeated registry entry, naming the settings and never a value held secret.
  Verify with unit tests of each default and refusal, the scenarios "The connection service's
  keyset is unreadable" and "One key is pinned for two uses" among them.
- [ ] 2.3 The database and its first Alembic revision: the connection rows (state, principal,
  client key, storefront, case, registries, `replaces` and the hold on both rows, the device
  code's hash, the consent request's id and origin, the exact consent record, the window's
  start, end cause), the issuer attempts (credential, issuer-owned identity, whole binding,
  state, key id, first acknowledgement), the sealed-set envelope, the owed reports and
  withdrawals, and the admission core's replay tables. No column holds a user code or an
  unsealed secret. It migrates at startup (`migrations-at-startup.md`), and its downgrade
  refuses. Verify with integration tests on both engines that a fresh database migrates and a
  second start finds it current.
- [ ] 2.4 Verify the section: 2.1–2.3's suites pass (unit; library integration on both
  engines), and `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none; no lane runs the service, and none is owed (D15).

## 2a. The seller-services document: signer, verifier and serving

Delivers the offline signing command, the verifier, and the service serving the configured
signed bytes (D5). It comes before the start route, which compares the consent's page with this
document. Service delta: "The seller-services document is signed, sequenced and expiring".
Touches the service's `seller_services` module, its command-line entry and one route.

- [ ] 2a.1 The document's model — `version`, a required `sequence` and `validUntil`,
  `generatedAt`, the `storefront-connection` and `payments` entries — and the offline signing
  command, signing through `market_identity` with a key file the operator names. Verify with
  unit tests that the signed bytes verify, and that a document with no `sequence` or
  `validUntil` is refused.
- [ ] 2a.2 The verifier: only configured pins, environment binding, expiry, and the highest
  accepted sequence per environment and pins; a lower sequence, or the same with other content,
  is refused; a key rotates only by overlapping pins. Verify with unit tests of each refusal.
- [ ] 2a.3 Serve `/.well-known/arkhai/seller-services.json` as the exact configured bytes, and
  `503` with no body for a document that fails the service's pins. Verify with an
  application-integration test of both.
- [ ] 2a.4 Verify the section: 2a.1–2a.3's suites pass (unit; application integration), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 3. The connection record, its state machine and the issuer ports

Delivers every state and transition as a compare-and-set, the window counted from its one start,
the gate on every send that could create a key, and the ports to every issuer (D2, D4, D8, D11).
Service delta: "A connection issues only what the account service's consent names", "Issuance is
recovered without a duplicate grant", "An unconfirmed revocation leaves the connection
revoking". Touches the service's domain modules only.

- [ ] 3.1 The connection's states and the attempt's (`awaiting`, `sealed`, `fenced`,
  `acknowledged`, `withdrawn`), and the window: its start recorded before the first issuance
  call, both bounds exclusive, the approval's end judged earlier by the clock tolerance and
  never later. Verify with unit tests of every transition and refused transition, a lapse at
  600 seconds and not at 599, a pending credential never held past the window, and each
  terminal attempt state staying terminal.
- [ ] 3.2 The ports, each returning typed outcomes with "unknown" and "not final" distinct from
  success and refusal, and a grant answer that proves nothing distinct from one that ends the
  connection (D8): the registry issuer (issue under an issuance id, withdraw, revoke by
  exact id); and the account service's consent request, state read, mint request, key state,
  report, withdrawal and readiness relay. Fakes of the ports serve the tests, taking the account
  service's messages from section 1a's vectors; none frames or signs another producer's
  message. Verify with unit tests driving the state machine through every outcome.
- [ ] 3.3 Issuance: the attempt and its whole binding recorded before each call; the registry
  keys first and the paid grant last, after a probe; the consent record verified by section 1's
  function before anything is issued; each create-capable send, new or repeated, made only while
  the approval and the window hold, the service is on and a fresh verified read shows the
  standing record `active`; a receipt's key revoked by exact id and confirmed before a new
  issuance id; a registry at its key limit taken as nothing minted; a grant that cannot
  succeed ending the connection; and a grant answered `issuance_unresolved`,
  `storefront_connections_off`, `grant_in_progress`, `grant_exists` or `grant_closed` ending
  nothing, repeated only under the same attempt while every gate holds, and settled by the key
  state once it will not be sent again. Verify with library-integration tests on both engines, among
  them each gate closed in turn sending nothing, an unknown outcome resolved by withdrawal once
  a gate closes, each of those five answers opening no second attempt and, still unanswered at the
  window's end, ending as an incomplete set, a failed paid attempt closed only on `revoked` for
  its exact key id or
  `not_minted`, and concurrent callers minting once.
- [ ] 3.4 Verify the section: 3.1–3.3's suites pass (unit; library integration on both
  engines), and `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 3a. Replacement, reports and ends

Delivers the hold a replacement keeps, the durable reports and withdrawals, and the evidence a
retirement or an end needs (D10, D17). Service delta: "Acknowledgements and ends are reported to
the account service until it answers", "Installation, replacement and disconnect follow the
consumed contract" (replacement), "Consent state ends or refuses a connection". Touches the
service's domain modules only.

- [ ] 3a.1 The replacement's hold on both rows by one compare-and-set, released only on
  authoritative terminal evidence, standing while the replacement is `installed`, `revoking`,
  `issuance_uncertain` or has a `verified` report unanswered. Verify with unit tests of the
  bind, a second replacement refused, and each release and each state that keeps the hold.
- [ ] 3a.2 The owed reports and withdrawals: written in the transaction that records the
  acknowledgement or the end, with D17's cause for each, and repeated until a signed, final
  answer; a report's answer confirming no revocation and closing no attempt. Verify with
  library-integration tests on both engines of each cause, a non-final answer asked again,
  `grant_missing` ending the report alone, and an unanswered report ending nothing.
- [ ] 3a.3 Retirement and ends on evidence: the predecessor retired once, on a report answered
  `verified` whatever its standing, or on its own standing ending `replaced`; kept where the
  withdrawal was ordered first; a start counted never approved only on D17's evidence, with
  `connection_not_found` silence otherwise; a standing `revoking` or `ended` ending the
  connection `replaced` or `disconnected` by its cause; and an unverifiable, absent or
  `slow_down` answer changing nothing. Verify with library-integration tests on both engines of
  every scenario of the reports requirement, for paid and introductions alike, and an
  interrupted retirement resumed.
- [ ] 3a.4 Verify the section: 3a.1–3a.3's suites pass (unit; library integration on both
  engines), and `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 4. Admission, the start and the one redemption

Delivers the signed storefront boundary, the start with its repeat, and the poll that delivers
the set once from its seal (D7, D8, D9, D11). Service delta: "Every connection request and answer
is signed", "A connection issues only what the account service's consent names" (the start),
"A connection's set is delivered once, all or nothing", "The delivered set is sealed
only for the window", "Each route declares its exact-retry resolution and holds no secret for
replay", "Starts are bounded globally". Touches the service's routes, admission and sealing
modules.

- [ ] 4.1 Admission through `kit/authenticated-requests`: each storefront route admitted only
  signed by its connection's principal as `seller`, every answer and refusal of an identified
  request signed, bound, dated by `validUntil` and `no-store`, the client proof on redeem and
  acknowledge, and D7's exact-retry kind on every route. Verify with application-integration
  tests of `request_stale`, another principal answered `404 connection_not_found`, a reused
  request id with another body, and a recorded answer keeping its first `validUntil`; and a unit
  test that every route declares its kind.
- [ ] 4.2 The start: its bounds and refusals, paid starts refused `payments_not_issuable` unless
  consent, grant and readiness are all configured, one consent request per connection under one
  id and origin, the consent's page compared with the signed document's, the device code issued
  here and kept only as a hash, and the user code relayed and never stored or logged. A repeat
  while pending answers a fresh device code only after the account service answered; the account
  service's `consent_requests_limited` is `429 starts_limited`, and its `consent_code_unavailable` and `storefront_connections_off` are
  `503 storefront_connection_unavailable`, the earlier device code standing; past the
  consent request's bound with nothing committed it is `503`; and once decided it is answered as
  applied. Verify with application-integration tests on both engines of each, a
  repeated start sending the same consent request under its first id and origin, the account
  service silent and the earlier code still working, the global cap and rate calling the account
  service for nothing, and a search of the database and logs finding no user or device code.
- [ ] 4.3 The poll and the seal: D7's answers; the whole set or none; the set sealed under
  `keyset-aead` with its record bound into the envelope, and reopened only by the exact repeat
  within the window and before an acknowledgement. Verify with application-integration tests on
  both engines of one redemption, its exact repeat within and after the window, a new poll
  refused `redemption_closed`, one issuer unresolved, a grant answered `issuance_unresolved`, an
  approval lapsing before the first poll,
  a denial, a seller's withdrawal before delivery, concurrent polls minting once, and a restart
  between an issuer's answer and the poll.
- [ ] 4.4 Verify the section: 4.1–4.3's suites pass (unit; application integration through an
  HTTP client signing as a storefront, on both engines), and `change-workflow run pre-commit
  serve-storefront-connections` reports no failure.
  End-to-end: none; no lane runs the service, and none is owed (D15).

## 4a. Acknowledgement, checks, payout status and disconnect

Delivers the remaining storefront routes (D3, D7, D10, D12). Service delta: "Installation,
replacement and disconnect follow the consumed contract", "Payout status fails closed on
anything but a verified ready answer", "The checks route is a claim that gates nothing",
"Connecting never publishes". Touches the service's routes.

- [ ] 4a.1 Acknowledge: exactly the delivered credentials, both proofs, the first move
  destroying the sealed set in its transaction, bounded by the window alone and allowed after
  the approval's end; `installed` advancing to `verified` with no deadline; the claim recorded
  as the storefront's; the answer not waiting for the report; and current state answered to the
  same body under a new request id. Verify with application-integration tests on both engines of
  each, an acknowledgement at exactly 600 seconds refused, a retry past retention answered
  `exact_retry_expired` and recovered, and a recorded answer past its `validUntil`.
- [ ] 4a.2 Checks, kept as a claim nothing reads; and disconnect, answering `revoking` until
  every issuer confirms and then `disconnected`. Verify with application-integration tests on
  both engines of each, an unconfirmed revocation, another seller's connection unknown, and no
  route calling a registry's listing routes.
- [ ] 4a.3 Payout status through the readiness port: only a verified state of the payments
  service is relayed, `valid_until` never later than its own, nothing recorded, and answered
  whatever the grant's configuration has become. Verify with application-integration tests of a
  stale, unverifiable, wrong-payee and absent answer and the account service's
  `payout_readiness_unavailable` each refused `503`, an introductions
  connection refused `409`, and a delivered connection answered after the grant's configuration
  is withdrawn. The fake port answers typed outcomes and signs no payments message.
- [ ] 4a.4 Verify the section: 4a.1–4a.3's suites pass (application integration on both
  engines), and `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 5. The delivery, its status and the fence

Delivers the three routes the account service calls (D2, D7, D9). Service delta: "Only a paid
connection receives the restricted payments grant, delivered in a request", "The custody state,
the mint request and the delivery principal are decided and read", "One attempt can be fenced,
exactly and once". Touches the service's delivery routes.

- [ ] 5.1 `PUT /v1/storefront-connection-deliveries/{a}` (`RECORDED`) and its `GET` (`RERUN`),
  admitted only from the pinned transfer signer as `connection-delivery`: the whole binding
  compared, the key id taken once from the first authenticated delivery or fence that is exact
  in every other member, the secret sealed in the transaction that moves the attempt, and the
  bound status as receipt. Verify with application-integration tests on both engines of each
  binding member differing, a late delivery fenced, `delivery_concluded`, another signer or
  role, a delivery overtaking its mint answer, a later id refused, a resend on `awaiting` after
  `exact_retry_outcome_unknown` sealing once, and a search of the database and logs finding no
  delivered secret in the clear.
- [ ] 5.2 `POST /v1/storefront-connection-deliveries/{a}/fence` (`RERUN`): one conditional write
  from `awaiting`, the current status answered otherwise. Verify with application-integration
  tests on both engines of a fence before, after and racing a delivery with one winner, its
  repeat after a later acknowledgement changing nothing, a differing binding, and an unknown
  attempt.
- [ ] 5.3 Verify the section: 5.1–5.2's suites pass (application integration through an HTTP
  client signing as the transfer signer, on both engines), replaying section 1a's delivery,
  status and fence vectors against the served routes, and `change-workflow run pre-commit
  serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 6. The recovery duty and the off switch

Delivers the one loop that finishes what the routes leave owed, and the switch that begins
nothing and still ends what is held (D8, D10, D17, D18). Service delta: "Switched off, the service
begins nothing and still ends what it holds", and the duty's part of the requirements sections 3
and 3a deliver. Touches the service's duty and composition root.

- [ ] 6.1 The duty, a lifecycle loop with pause and an authenticated single step running the same
  handler (`implementation.md`, "Operator lifecycle controls"): the lapse, unconfirmed
  revocations, consent-state reads, owed reports and withdrawals with backoff, and interrupted
  retirements. Verify with application-integration tests on both engines, stepping the duty on
  held time: a lapse and an acknowledgement contending with one winner, destruction on an
  acknowledgement leaving keys live and any other revoking them, a silent account service
  ending nothing, an approval's expiry after delivery ending nothing, and a restart resuming
  each kind of owed work.
- [ ] 6.2 The off switch, one setting: D18's refused and served columns, a delivery fencing its
  attempt, no consent, mint or registry issuance sent, and no sealed secret read. Verify with
  application-integration tests of each entry of both columns, a repeated redemption refused
  with the seal unopened, an undelivered set lapsing and revoked, a disconnect completing, and
  the seller-services bytes unchanged.
- [ ] 6.3 Verify the section: 6.1–6.2's suites pass (application integration on both engines),
  and `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 7. The producer publication and its replay

Delivers `storefront-connection.v1`: the schema of the six storefront and three delivery routes,
the client proof and the seller-services document, with examples and refusal vectors the
service's own tests replay (D13). Service delta: "The connection contract is published and held
by the producer's tests". Touches the service's `contract_data/` and contract tests.

- [ ] 7.1 Write `storefront-connection.v1.schema.json` and `storefront-connection.v1.vectors.json`
  under `domains/compute/storefront-connection-service/src/compute_storefront_connection_service/contract_data/`,
  declaring the served version beside them. They cover signed requests and answers, client
  proofs, every refusal code of D7, each retry kind, a redemption recovered within the window
  and refused after it, the seller-services refusals, a start whose page differs from the
  document's, and the switched-off answers. The consent, delivery, fence and status forms refer
  to the identity kit's definition and are not restated. Verify with a contract test that
  replays every vector against the served service, fails when a served form differs from the
  committed one, and fails when a refusal code or route of D7 has no vector.
- [ ] 7.2 Verify the section: 7.1's suite passes (contract, through the served application), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure. The
  publication is called reviewed only once this round's implementation review is triaged and the
  round advances (D13); no consumer takes it before then.
  End-to-end: none, and none is owed (D15).

## 8. The registry issuer adapter

Delivers the adapter of section 3's registry port, as the scoped issuer principal (D4). Service
delta: "Registry keys are minted only through a scoped issuer principal", "Issuance is recovered
without a duplicate grant". Waits for the registry's reviewed publications of issuance recovery
and of the scoped issuer principal.

- [ ] 8.1 Alignment: vendor both reviewed publications under the service's `contract_data/`, each
  with its version and digest recorded. Where either differs from D4 or D8 in more than the
  names D4 leaves to it — an answer, the issuer's admission, the key limit or a recovery rule —
  stop: it is a design question. Verify with a contract test holding the vendored files to
  their digests.
- [ ] 8.2 The adapter: signed as the issuer principal; each registry reached only through its
  pin, each answer verified under the pinned principal, and no redirect followed; the authority
  stated as the publication states it; a key taken once, a receipt's key revoked by exact id;
  withdrawal once the approval lapses; and no manual mint. Verify with library-integration
  tests against a double whose every message comes from the vendored cases, among them a lost
  answer resolved by a receipt and a new issuance id, a mismatched authority, the key limit
  then a retry under the same id, and a start naming an unpinned registry.
- [ ] 8.3 Verify the section: 8.1–8.2's suites pass (contract; library integration on both
  engines), with one application-integration case of an introductions connection issued through
  the adapter, and `change-workflow run pre-commit serve-storefront-connections` reports no
  failure.
  End-to-end: none, and none is owed (D15).

## 9. The account service's consent, grant and report adapters

Delivers the adapters of section 3's consent, state, mint, key-state, report and withdrawal ports
(D1, D2, D17). Service delta: "A connection issues only what the account service's consent
names", "Only a paid connection receives the restricted payments grant, delivered in a request",
"Acknowledgements and ends are reported to the account service until it answers". Waits for the
account service's reviewed publication of an implementation that replays section 1a's vectors.

- [ ] 9.1 Alignment: vendor that publication under the service's `contract_data/` with its
  version and digest recorded, and hold it to section 1a's vectors. Any difference is a design
  question: stop. Verify with a contract test of the digests and of the two sets agreeing.
- [ ] 9.2 The adapters: signed as `connection-service` to the one pinned endpoint over a channel
  whose certificate is verified under the configured trust anchor, no redirect followed; every
  answer verified under the consent signer; the consent request re-signed under its one id and
  origin; each refusal mapped as D1 maps it, one the tables do not give proving nothing. Verify
  with library-integration tests against a double whose every message comes from the vendored
  publication: a record naming more than the request, a mint repeated under its attempt,
  `attempt_pending` asked again, each of the four grant refusals D8 names ending the connection,
  each answer that proves nothing ending nothing and opening no other attempt, an unverifiable
  answer taken as silence, and a non-final report repeated.
- [ ] 9.3 Verify the section: 9.1–9.2's suites pass (contract; library integration on both
  engines), with one application-integration case of a paid connection from start to `verified`
  through the adapters and one of its replacement, and `change-workflow run pre-commit
  serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 8a. Qualifying the clock evidence for paid readiness

Delivers the service's own clock-evidence adapter and its qualification (D3, D16; design review
55 F5). Paid readiness composition, paid starts and closeout wait for it; introductions do not.
The connection service owns it. It waits on no consumer's work.
Note (design review 59): the adapter supplies error widths for the process time source's reading
and no instant of its own (D3); planning carries that port shape, the three kept values of the
later-negative order and their cases into round 2's tasks.

- [ ] 8a.1 Evaluate candidate tools, one qualified independently for a storefront's clock checks
  among them where there is one, reusing that qualification effort where it fits, on disposable
  Compose and Kubernetes installations; this may run before dependent work. A candidate's
  qualification elsewhere is not evidence for this service.
- [ ] 8a.2 Qualification gate: for one named tool and version and each deployment kind, record
  evidence that each reading of the installed wall source gets widths from current evidence of
  one sample generation, read before and after it; that truncation, drift and suspended time are
  included within stated coverage and the derived interval contains UTC; that loss of
  synchronization, staleness, a generation mismatch, a clock step, a restart and a suspension
  each give no interval; and that the widest interval and measured request times satisfy D3's
  inequalities with the producer's reviewed `P`. Review gate: an independent review of that
  record before composition. Where no candidate qualifies, stop and return to design; implement
  no new source.
- [ ] 8a.3 The production adapter over the qualified evidence. Paid readiness is composed with it
  only after section 9a's verification (design review 59 F4), a step planning places after 9a.
  Verify against the qualification's cases; no production operation.

## 9a. The payout readiness adapter

Delivers the adapter of the readiness port (D3). Service delta: "Payout status fails closed on
anything but a verified ready answer". Waits for the payments service's reviewed publication of
its signed, self-contained readiness answer, and for section 9. Its verification and tests
against the clock-evidence double proceed on that reviewed publication (which must protect against
incompatible change, D3); composing paid readiness waits for section 8a.

- [ ] 9a.1 Alignment: vendor that publication under the service's `contract_data/` with its
  version and digest recorded, and confirm the answer verifies without the request that fetched
  it and names the payee, environment, state, `readAt` and `validUntil`. Where it does not, stop:
  the gate is not met (D3). Verify with a contract test of the digests and of the publication's
  own verification vectors.
- [ ] 9a.2 The adapter: the exact bytes taken from the relay and verified under the pinned
  payments signer, for the connection's payee and environment, current on this service's clock
  with no leeway, relaying only the published state names. Verify with library-integration tests
  over the vendored vectors: each refused case answered `503 storefront_connection_unavailable`,
  and a relay whose own signature holds and whose content does not refused.
- [ ] 9a.3 Verify the section: 9a.1–9a.2's suites pass (contract; library integration), with an
  application-integration case of payout status through the adapter, and `change-workflow run
  pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 10. The chart, the Compose entry and the operator documents

Delivers the service's deployment and its operator procedures (D5, D14, D18, D19). Touches
`helm/charts/storefront-connection-service/`, `compose/storefront-connection.yml` and
`docs/operator-handbook.md`.

- [ ] 10.1 A chart of its own, `helm/charts/storefront-connection-service/`, not among the
  umbrella release's dependencies: configuration mounted from files, the credential and keyset
  from Secrets read-only with their paths rendered from the mounts, and a `Recreate` strategy
  where its database is a single-writer store (`service-databases.md`), as `helm-charts.md`
  gives it. Verify with its render tests (`chart-render-tests.md`), the off switch and each pin
  rendered among them, and the umbrella chart rendering unchanged.
- [ ] 10.2 A Compose entry, `compose/storefront-connection.yml`, from committed files with a
  `.example` for its secret inputs and no fallback (`compose-stacks.md`). Verify with a static
  configuration test (`static-configuration-tests.md`) that the stack parses and names only its
  files.
- [ ] 10.3 Operator procedures in `docs/operator-handbook.md`, a new section "The storefront
  connection service": configuring its pins; signing and publishing a seller-services document
  with an increased `sequence`; rotating that key by overlapping pins; rotating its keyset;
  switching it off and what it goes on ending; and reading a connection that stays `revoking` or
  `issuance_uncertain`. Verify the documented commands run as written against the Compose entry
  with synthetic keys.
- [ ] 10.4 Verify the section: 10.1–10.3's suites pass (static; chart render), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none; no lane deploys the service, and none is owed (D15).

## 11. Closeout

- [ ] 11.1 Comment hygiene: run `change-workflow check change-names
  serve-storefront-connections`, `change-workflow check task-references
  serve-storefront-connections` and `make check-comment-hygiene`; a finding returns the change
  to implementation.
- [ ] 11.2 Import placement: confirm every import the change added is at module level or states
  its reason; one that should move returns the change to implementation.
- [ ] 11.3 Documentation compliance: re-check D1–D19 against `openspec/README.md`,
  "Documentation placement", and each destination below.
- [ ] 11.4 Narrative compression: shorten the completed tasks' notes to final behaviour,
  evidence and destinations.
- [ ] 11.5 Roadmap currency: no goal or gap row of `docs/development/ROADMAP.md` names this
  change; confirm none should and record that disposition, or record what it closes.
- [ ] 11.6 Campaign index currency: update this change's row in `openspec/changes/README.md`
  (no campaign), and run `make check-change-index`.
- [ ] 11.7 Packaging (`openspec/README.md`, "Packaging"): run `make check-packaging` and resolve
  every failure, then `make check-architecture-change CHANGE=serve-storefront-connections`,
  which must find no exception row this change owns.
- [ ] 11.8 End-to-end pipeline (`openspec/README.md`, "End-to-end pipeline"): record the run the
  latest passing validation gathered and its result; no scenario exercises the service, and the
  existing lanes cover the packages section 1b repins.
- [ ] 11.9 Promotion: write the design-promotion record and promote each decision, then run
  `make check-spec-index CHANGE=serve-storefront-connections`:
  - D1–D5, D7–D12, D17–D19: `openspec/specs/storefront-connection-service/spec.md`, written by
    the archive from the delta.
  - D1, D2, D4, D5, D8, D13, D17: the capability's new companion, an `architecture.md` beside
    that `spec.md`: the consent's two records, the delivery, its status and the fence, issuer
    recovery, the window and the one redemption, the reports and what each party decides, the
    seller-services trust and its scope against TUF, and the producer publication. Its row,
    naming both documents, in `openspec/specs/README.md`, "Capabilities".
  - D5, D11, D14, D18, D19: a new `configuration.md` beside that `spec.md`, every setting of 2.2
    with its type, default and refusal.
  - D15: a new `testing.md` beside that `spec.md`, the levels and doubles; and
    `docs/development/TESTING.md`, "Private Service Dependencies", the service's doubles.
  - D1, D2, D3, D14, D17–D19: `openspec/specs/marketplace-identity/spec.md` (the archive), and
    its `architecture.md`, "Account login and the account service": the consent and paid-grant
    wire, the order a first grant is judged in and its prerequisite, its two signers and two
    roles, and the vectors a service implements against.
  - D14: `docs/development/ARCHITECTURE.md`, "Runtime service map", the service;
    `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Per-domain stack composition" and "Stateful
    service persistence", its chart, Compose entry and database; `AGENTS.md`, "Exceptions to
    shared guidance", the service in the signing-credential row; and
    `docs/guidance/repository/service-configuration.md`, "Secrets travel in a secret profile or
    overlay file", the service's setting beside the others that rule lists.
  - D1–D3, D17 and the owner's allocation: `docs/development/ARCHITECTURE.md`, "Authority
    boundaries": rows for the exact consent, its standing record and credential custody (the
    account service), connection delivery and installation (this service), and payout readiness
    (the payments service).
  - D5's and D18's procedures are in the operator handbook (10.3).
  - D6, D16: no permanent destination.
- [ ] 11.10 Guidance placement: read what 11.9 wrote in `AGENTS.md` and the guidance files, and a
  row of `docs/guidance/repository/published-packages.md`, "Published packages", where section 2
  added one, against the layer test; run `make check-guidance`.
- [ ] 11.11 Documentation citations: run `make check-doc-citations
  CHANGE=serve-storefront-connections` and resolve every citation it reports, then
  `change-workflow openspec validate serve-storefront-connections --strict`.
- [ ] 11.12 Archival: `change-workflow openspec archive serve-storefront-connections -y`, merging
  the `storefront-connection-service` and `marketplace-identity` deltas, then read both
  permanent specifications against the code that shipped. Archiving lands nothing: the branch
  stays held until the owner decides.
