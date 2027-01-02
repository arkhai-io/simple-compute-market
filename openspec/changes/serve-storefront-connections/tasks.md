# Tasks

Amended 2026-12-23 against the design as reviewed through design review 67. Sections 1–1b were
implemented, reviewed and validated under the plan of 2026-12-22; their checked tasks and notes
stand as written. Sections 1 and 1a gain correction tasks (1.5–1.10 and 1a.6–1a.12), one round
together, which carry every disposition of the round's owner's notes and implementation review
and what the design has settled since. The sections after 1b were not started, and those the
design changed are replanned, each saying so at its top.

**The gate on everything later.** No section after 1b starts until the correction is reviewed,
validated and triaged to advance. Only then are the vectors a reviewed publication (D13, D16).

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
opens with an alignment task that stops for design on any difference (D6, D13). Section 8a
qualifies this service's clock evidence, and section 10a alone composes paid readiness, on 8a's
independently reviewed record, section 9a and Payments' activation record (D3, D16). Sections 9a
and 10 do not wait for 8a. The branch is held from landing until the owner decides.

In every section, "both engines" is SQLite and PostgreSQL, every instant is read from the
process's one time source, waits and deadlines run on monotonic time, both are stepped in tests
and never slept, and "the service delta" and "the identity delta" are this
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

  **Correction, replanned 2026-12-23.** Tasks 1.5–1.10 correct this section, and 1a.6–1a.12 the
  next, as one round. They supersede what 1.1–1.3 and the notes above state only where they say
  so. The forms listed above as provisional are settled as D1 now states them: `slow_down` at
  400, the `{code}` body, the identifier's alphabet and length, `cause` left out while `active`,
  and an `expired` approval that keeps its records where it was given. Where each accepted
  disposition is carried:

  | Disposition | Task |
  |---|---|
  | O1, the approval's two bounds, each judged by its own party | 1.7, 1a.8 |
  | O2, refusals that prove nothing, stated per operation | 1.5 |
  | O3, the prerequisite's hold kept to its own proof | 1a.8 |
  | O4, every embedded consent record verified | 1a.10 |
  | F1, the readings the vectors marked open | 1a.7, 1a.8, 1a.9 |
  | F2, an end by custody status and the first cause | 1a.9 |
  | F3, the missing requests, records and refusals | 1a.7 |
  | F4, after-states, case names and paths | 1a.10 |
  | F5, one comparison of an attempt's whole binding | 1.8 |
  | F6, a committed deterministic generator | 1a.6 |
  | F7, a refreshed wheel install | 1a.11 |
  | F8, checks named and not numbered | 1a.10 |
  | F9, the stale version in a README | 1.9 |
  | F10, F11, a `withdrawn` status names its key; no permission both delivered and retained | 1.6, 1a.7 |
  | Design reviews 55–67: the outage answer, the call's mark, a prerequisite with no held secret, each hold's proof | 1.5, 1a.8 |

  Validation 50 passed and left nothing to dispose of; it is evidence for the commit it names
  and not for the corrected tree. D3's comparisons and the activation record touch no form of
  this wire: the relay stays opaque bytes.

- [x] 1.5 In `kit/identity/src/market_identity/storefront_connection_consent.py`, add
  `paid_connections_unavailable`, 503 and non-final, to the consent request and the grant alone,
  and state what a refusal proves on the operation and not on the shared code (D1, D2 items 5
  and 6, D8). Every refusal of a delivery, a status read or a fence proves nothing,
  `malformed_request` included. At a grant, `storefront_connections_off`,
  `paid_connections_unavailable`, `consent_not_approved`, `issuance_unresolved`,
  `grant_in_progress`, `grant_exists`, `grant_closed`, `attempt_pending` and
  `connection_not_found` prove nothing. This corrects 1.2's three non-final codes to four.
  Verify with unit tests of every operation and refusal pair's status, finality and what it
  proves, `malformed_request` differing between a delivery and a consent request, and a refusal
  an operation does not list proving nothing.
- [x] 1.6 In the same module, refuse a custody status `withdrawn` with a null `key_id`, and a
  paid detail whose `retained` permission is also delivered (D1, D2 item 3). Verify with unit
  tests of each, of `awaiting` and `fenced` still admitting a null id, and of the identifier at
  1, 128 and 129 characters and with a refused first character.
- [x] 1.7 In the same module, give the approval's two judgements apart (D1): the account
  service's, both bounds, the approval instant inclusive and the end exclusive; and the
  connection service's, the end alone, earlier by the tolerance its caller states and never
  later. Neither adds leeway, and no function judges the approval instant for the connection
  service. Verify with unit tests at each bound, one second either side, and with a tolerance.
- [x] 1.8 In the same module, give one operation that takes the plain binding of any message
  about an attempt and compares two whole, the key id included where both state one; a null id,
  admitted only in `awaiting` and `fenced`, is compared on the rest (D2, "The binding" and item
  3). Verify with unit tests that a grant, delivery, fence and status of one attempt compare
  equal, and that a difference in each single member, nested ones included, does not.
- [x] 1.9 In `core/storefront-client/README.md`, drop the version from the line naming the
  identity kit, so that it cannot go stale again. Verify by reading; that package already
  carries this change's one bump.
- [x] 1.10 Verify the correction of section 1: 1.5–1.8's suites pass (unit). The kit stays at
  0.10.0, since a change bumps a package once (`package-versions.md`, "Versioning policy"). Run
  `make lock` over the corrected tree and commit whatever it rewrites; `make check-locks` and
  `make check-version-bumps CHANGE_BASE=origin/dev` pass, and the search 1b.1 names still finds
  every exact pin at 0.10.0. `change-workflow run pre-commit serve-storefront-connections`
  reports no failure.
  End-to-end: none; no lane runs the wire, and none is owed (D15).

  Notes of the correction of section 1. Evidence for 1.5–1.8:
  `test_storefront_connection_consent.py`, unit, passed, inside the identity kit's whole unit
  directory of 1086 passed, the vector replay included. Before the source edits the corrected
  file failed 89 of its tests. `make check-architecture` passed. 1.9 was verified by reading.

  What a refusal proves is now `Operation.proves_nothing(code)`; `Refusal` keeps only its status
  and finality. The approval's judgements are `ConsentRecord.holds_for_account_service` and
  `holds_for_connection_service`, which replace `approval_holds`. Whole bindings are compared by
  `same_attempt_binding`. The committed vectors needed no change to keep passing; 1a.6–1a.10
  bring them to the corrected forms.

  Outside the plan and left as it is: `core/storefront-client/README.md` also names that
  package's own version, 0.31.0, which is stale.

  1.10 evidence, on the tree holding the corrections, before this record of it: `make lock`
  rewrote nothing; `make check-locks` and `make check-version-bumps CHANGE_BASE=origin/dev`
  passed; all 25 exact identity-kit pins are at 0.10.0; and the whole pre-commit passed against
  `origin/dev`, the packaging check and `make test` among its steps. Some suites skipped tests,
  and a skipped test is no evidence; the registry's and introduction custody's PostgreSQL passes
  ran 373 and 116 tests and they passed. The unit file of 1.5–1.8, run against the commit before
  this correction, failed there: 89 tests failed and 95 passed. No end-to-end lane, chart
  release or hosted service ran.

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

  **Correction, replanned 2026-12-23**, one round with 1.5–1.10. Identity delta: beyond the
  requirements above, "A standing record keeps the first cause recorded for its end" and "An
  account's paid issuance is held until each issuance is settled by its own proof". Touches
  `kit/identity` only. The readings and `unstated` cases listed above are settled by D1, D2 and
  D17, and a marker goes only with the case that shows its settled reading.

- [x] 1a.6 Commit the generator, `kit/identity/tests/unit/build_connection_vectors.py`, which
  writes the whole of `vectors.json` from the synthetic development keys and fixed instants it
  names, reading no clock, randomness, environment or network. First reproduce the committed
  file with it, so that later differences are the correction's own; then make 1a.7–1a.9 through
  it, never by editing the file. Verify with a unit test that generates the file twice and
  finds both equal, byte for byte, to the committed one.
- [x] 1a.7 Add the missing messages (D1, D2). An introductions consent request and its record,
  and a replacement's request and record; refused forms for a permission both delivered and
  retained, a `withdrawn` status with no key id, and an identifier outside its alphabet or
  length; and a vector for every refusal an operation declares, among them
  `paid_connections_not_offered` and `paid_connections_unavailable` on a consent request,
  `connection_not_found` on the grant, key state, report, withdrawal and readiness,
  `consent_mismatch` on the report and the withdrawal, and `attempt_not_found` on the status
  read. Verify with a unit test that derives the declared pairs from the kit's operations and
  fails on any with no vector, and one requiring both cases and a non-null `replaces` among the
  requests and the records.
- [x] 1a.8 Bring the grant cases to every row of D2's "The vector cases", correcting those that
  differ. Added: a grant before the approval instant; a passing outage alone, with the account
  held, with the gate shut, read and then repeated, and met after the attempt is recorded; the
  recovery of an unmarked attempt after a bound, and inside the bounds with its prerequisite
  unknown; the recovery of a marked attempt; a closure and a mark racing, each order; a
  prerequisite answered with no secret held, and one of unknown outcome found so later; another
  connection's grant while a key is unmarked, `awaiting` and `sealed`, then after `acknowledged`
  and after the exact key's confirmed revocation; a key never sent; and an ordinary end with a
  known retained key. Each hold is cleared by its own row of "The account's paid hold" alone: a
  prerequisite found issued after a withdrawal holds the account until that exact key's
  revocation is confirmed, and a known retained key holds none. Remove the `provisional` and
  `unstated` members and the tests' sets for them. Verify with 1a.3's model, extended to the
  outage, the marks and each hold's proof, finding every answer, record, hold and call count,
  with no case making a second call.
- [x] 1a.9 Bring the other sequences to D1, D2 item 6 and D17: an end by a `fenced` and by a
  `withdrawn` status before the withdrawal, after it, and with it repeated, each step stating
  the cause, the key's state and the hold; a status contradicting a recorded acknowledgement,
  changing nothing; a `sealed` status read on to `acknowledged` and to `withdrawn`; and a read
  of a given approval after its end, `expired` with its records kept. Refuse in the kit's form a
  state read whose `approved`, or whose `expired` with a record, contradicts its own `read_at`
  and `valid_until`, and correct `no_report_ends_nothing`, which reads `approved` past that end.
  Verify with unit tests of the form at the bound, and of each sequence by 1a.10's replay.
- [x] 1a.10 Make the replay check what a vector states. For every step, message and event alike,
  `after` is required and each of its members follows from the steps before it, by a model in the
  tests and not in the kit; the request path is its operation's; every embedded consent record
  verifies under the consent signer for its own connection and details; bindings are compared by
  1.8's operation; the names of all messages, refused messages, records, sequences and grant
  cases are pinned; and the test docstring names the checks it means and no case number. Verify
  that altering one `after` member, one path, one embedded record, and removing one case of each
  kind, each fails, in tests over altered copies.
- [x] 1a.11 Pass `--refresh` where `kit/identity/tests/integration/test_wheel_vectors.py`
  installs, so the wheels it built are the ones read. Verify that test (library integration)
  replaying the corrected vectors, and their count, from the installed wheel alone.
- [x] 1a.12 Verify the correction of section 1a: 1a.6–1a.11's suites pass with section 1's (unit;
  library integration), `make check-architecture` finds no new dependency, no `provisional` or
  `unstated` member remains, and the section's list of the vector showing each scenario is
  brought up to date for the identity delta as it now stands. `make lock` leaves the tree
  unchanged, and `change-workflow run pre-commit serve-storefront-connections` reports no
  failure. The vectors are a reviewed publication only once this correction is reviewed and
  validated and its triage advances (D13, D16).
  End-to-end: none, and none is owed (D15).

  Notes of the correction of section 1a. 1a.6: the committed file as section 1a left it was first
  reproduced byte for byte, by the script that had written it, recovered from the change's
  implementation transcript; the committed module was then written from it, so that each later
  difference is the correction's. The answers and after-states are written out in the generator,
  and the replay's two models, `tests/unit/connection_vector_models.py`, derive them again.

  The list above of the vector showing each scenario stands, with these for what the correction
  adds (S a sequence, G a grant case, R a refused message, C a consent record):
  - First cause kept: S `end_by_fenced_status_before_the_withdrawal`, the fenced status first;
    `end_by_withdrawn_status_before_the_withdrawal`, the withdrawal following;
    `end_by_withdrawn_status_after_the_withdrawal`, the withdrawal first; the other three
    `end_by_*` sequences, each status's remaining orders;
    `status_contradicting_a_recorded_acknowledgement`.
  - The account's paid hold: G `another_connection_held_until_the_key_is_acknowledged`, before
    the send and while `sealed`; `another_connection_held_until_the_key_is_confirmed_revoked`;
    `minted_key_never_sent_and_closed_to_sending`;
    `ordinary_end_with_a_retained_key_still_to_revoke`;
    `eligible_lapse_with_the_retained_key_still_to_revoke`. The held attempt completing: S
    `fence_loses_to_a_sealed_delivery`, `sealed_status_read_on_to_acknowledged`.
  - Prerequisite without its secret: G `prerequisite_secret_not_held`,
    `unknown_prerequisite_found_with_no_secret`.
  - Outage, apart from the paid gate: G the `outage_*` cases; S
    `paid_dependency_failing_at_a_consent_request`,
    `paid_connections_not_offered_at_a_consent_request`.
  - Mark, closure and recovery: G the `recovery_*` cases, `closure_wins_the_race_with_the_mark`,
    `mark_wins_the_race_with_a_closure`, `grant_before_the_approval_instant`.
  - State read and refusals: S `given_approval_read_after_its_end`,
    `sealed_status_read_on_to_withdrawn`, `status_of_an_unknown_attempt`, `grant_for_an_unknown_connection`,
    `report_and_withdrawal_of_an_unknown_connection`,
    `report_and_withdrawal_naming_other_details`; S `report_repeated_after_an_end`, now a
    replacement's; R `approved_past_its_end`, `expired_before_its_end`,
    `withdrawn_status_without_a_key`, `permission_delivered_and_retained`,
    `identifier_outside_its_alphabet`, `identifier_too_long`; C `accepted_introductions`,
    `accepted_replacement`.
  `minted_key_not_yet_marked_holds_the_account` is replaced by the two
  `another_connection_held_until_*` cases. The readings and `unstated` cases above are settled
  and no marker remains.

  For the review: D1's example of a state read shows `approved` with a `read_at` past its
  `valid_until`, against D1's own text and 1a.9, which the form follows.

  1a.6–1a.10 evidence: the kit's unit tests passed (1235), the generator's reproduction test
  among them, and `make check-architecture` passed. Two fresh-context checks: the first found
  prior states, after-states and placements that contradicted D2, and checks that could not fail;
  the second found one vacuous step and two loose checks. All were fixed. The fixes to the second
  were checked by the tests and not reread by a reviewer.

  1a.11 and 1a.12 evidence, on the tree committed as this correction: `make lock` left the tree
  unchanged, and `make check-locks` and `make check-version-bumps CHANGE_BASE=origin/dev`
  passed. `change-workflow run pre-commit serve-storefront-connections --base origin/dev`
  passed. The kit's unit and library integration suites ran 1261 tests with none skipped, the
  wheel test among them, which holds the installed wheel's replayed count equal to the file's,
  323 signed vectors. Across the other suites no test failed; some were skipped, and a skipped
  test is no evidence: the PostgreSQL tests the default passes skip ran in the PostgreSQL passes,
  373 and 116, and passed, and 52 others in the compute and VM IaC, grant admission, VM
  storefront, end-to-end package and scripts suites did not run. Run against the commit before,
  the consent form's tests failed on the two contradicting state reads and passed the rest (2
  failed, 188 passed). The vector tests and the generator are new or replaced with their
  vectors, so have no earlier behaviour to fail against. No end-to-end lane ran.

  Fixes from the triage of the correction round's implementation review (`78-implementation`),
  beside its passed validation, for sections 1 and 1a:
  - F1: three grant cases, each hold cleared by its own proof:
    `paid_call_refused_by_the_provider`, `unknown_paid_call_proven_to_have_issued_nothing` and
    `unknown_paid_call_key_found_and_revoked`. No case states what a repeated grant answers
    after a marked paid call is proven to have issued nothing.
  - F2: the sequence model ignores a terminal status against one already verified and holds the
    account from the attempt's recording; sequence `status_contradicting_a_verified_status`,
    and `delivery_overtakes_the_mint_answer` states the hold.
  - F3: D1's example of a state read past its approval's end reads `expired`.
  - F4 (section 1, task 1.9): the storefront client's README names no version of its package.
  - F5 (section 1, task 1.5): `consent_mismatch` proves nothing at a grant, in the kit, its unit
    table, the connection service delta and D8.

  The vector showing each scenario gains, under "The account's paid hold", the three grant cases
  of F1, and, under "First cause kept", the sequence of F2.

  Evidence, on the tree committed as these fixes, before this record of it. Unit: the consent
  form's tests, the vector replay and the generator's reproduction test, inside the identity
  kit's unit and library integration suites, 1271 passed and none skipped. The consent form's
  test file run against the commit before failed on the grant's `consent_mismatch` and passed
  the rest (1 failed, 189 passed). The vector file replayed by the models of the commit before
  was rejected on `delivery_overtakes_the_mint_answer`, the new sequence and the three new grant
  cases. `change-workflow run pre-commit serve-storefront-connections --base origin/dev`:
  `[change-workflow] pre-commit at 4b01c0fd917654aa95dd808e80a9b016afb3dc2b: passed, exit 0`,
  the packaging check and `make test` among its steps; some suites skipped tests, and a skipped
  test is no evidence. A fresh-context check found that the revocation step accepted a call of
  unknown outcome with no key found, that the model set the account's hold at the mint's answer
  rather than at the recording, that it did not take a prior terminal state as verified, and one
  comment pointing at a table it did not name. All were fixed, with a test of the first; those
  fixes were checked by the tests and not reread by a reviewer. No end-to-end lane ran.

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

Replanned 2026-12-23 against the reviewed design: 2.2 and 2.3 gain D3's settings and record.
Delivers the executable, its settings and pins, its database with a forward-only migration
chain run at startup, and its credential and keyset files (D11, D14, D18, D19). Identity delta:
MODIFIED "A signing service reads its credential from a file its configuration names". Service
delta: "Each signer is pinned for its one use". Touches
`domains/compute/storefront-connection-service`, the build and package declarations, and the
locks.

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
  duty's interval and backoff; replay retention, 24 hours by default; the one off switch; and,
  for payout readiness (D3), the payout request's deadline and its reserve, the pinned
  environment, signing service identity, contract version and digests, and an optional activation
  record naming those, the evidence's revision and `P`. `P` has no default, and an absent or
  mismatched record is not a startup refusal: it leaves paid readiness closed (section 3b).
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
  withdrawals, the one record of negative readiness answers per payee and environment (the upper
  bound, the unjudged mark, the greatest `readAt`, the certifying qualification and the
  revision, D3), and the admission core's replay tables. No column holds a user code or an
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

Replanned 2026-12-23 against the reviewed design: 3.3 gains the outage answer and the fenced
live attempt. Delivers every state and transition as a compare-and-set, the window counted from
its one start, the gate on every send that could create a key, and the ports to every issuer
(D2, D4, D8, D11). Service delta: "A connection issues only what the account service's consent
names", "Issuance is recovered without a duplicate grant", "An unconfirmed revocation leaves
the connection revoking". Touches the service's domain modules only.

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
  function before anything is issued; each create-capable send, new or repeated, made only
  while the approval and the window hold, the service is on and a fresh verified read shows the
  standing record `active`; a receipt's key revoked by exact id and confirmed before a new
  issuance id; a registry at its key limit taken as nothing minted; a grant that cannot succeed
  ending the connection, as does an attempt the account service's fence moved to `fenced` while
  the connection is live, each with the cause `failed`; and a grant answered
  `issuance_unresolved`, `storefront_connections_off`, `paid_connections_unavailable`,
  `consent_not_approved`, `grant_in_progress`, `grant_exists` or `grant_closed` ending nothing,
  repeated only under the same attempt while every gate holds, and settled by the key state
  once it will not be sent again. Verify with library-integration tests on both engines, among
  them each gate closed in turn sending nothing, an unknown outcome resolved by withdrawal once
  a gate closes, each of those seven answers opening no second attempt and, still unanswered at
  the window's end, ending as an incomplete set, a failed paid attempt closed only on `revoked`
  for its exact key id or `not_minted`, and concurrent callers minting once.
- [ ] 3.4 Verify the section: 3.1–3.3's suites pass (unit; library integration on both
  engines), and `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 3a. Replacement, reports and ends

Replanned 2026-12-23 against the reviewed design: 3a.2 and 3a.3 follow D10's and D17's ends and
first recorded cause. Delivers the hold a replacement keeps, the durable reports and
withdrawals, and the evidence a retirement or an end needs (D10, D17). Service delta:
"Acknowledgements and ends are reported to the account service until it answers",
"Installation, replacement and disconnect follow the consumed contract" (replacement), "Consent
state ends or refuses a connection". Touches the service's domain modules only.

- [ ] 3a.1 The replacement's hold on both rows by one compare-and-set, released only on
  authoritative terminal evidence, standing while the replacement is `installed`, `revoking`,
  `issuance_uncertain` or has a `verified` report unanswered. Verify with unit tests of the
  bind, a second replacement refused, and each release and each state that keeps the hold.
- [ ] 3a.2 The owed reports and withdrawals: written in the transaction that records the
  acknowledgement or the end, with D17's cause for each, sent without waiting for a status
  read, and repeated until a signed, final answer, a signed standing record being final
  whatever cause it names; a report's answer confirming no revocation and closing no attempt.
  Verify with library-integration tests on both engines of each cause, a withdrawal answered
  with another first cause taken as final, a non-final answer asked again, `grant_missing`
  ending the report alone, and an unanswered report ending nothing.
- [ ] 3a.3 Retirement and ends on evidence: the predecessor retired once, on a report answered
  `verified` whatever its standing, or on its own standing ending `replaced`; kept where the
  withdrawal was ordered first; a start counted never approved only on D17's evidence, with
  `connection_not_found` silence otherwise; a standing `revoking` or `ended` ending a
  connection still live here by its cause, `replaced` as `replaced`, `failed` or `lapsed` before
  the set was delivered as `expired`, and otherwise `disconnected`, while a connection already
  ending keeps the end it recorded; and an unverifiable, absent or
  `slow_down` answer changing nothing. Verify with library-integration tests on both engines of
  every scenario of the reports requirement, for paid and introductions alike, and an
  interrupted retirement resumed.
- [ ] 3a.4 Verify the section: 3a.1–3a.3's suites pass (unit; library integration on both
  engines), and `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 3b. A readiness answer's currency: the clock-evidence port, the bound and the wait

Added 2026-12-23. Delivers the judgement of whether a verified answer is current, against ports
(D3). Service delta: "A readiness answer is used only while clock evidence proves it current",
its clock, activation-record and wait parts. Touches the service's readiness domain modules only;
`tools/injected-time` is unchanged, and nothing here verifies a Payments message.

- [ ] 3b.1 The clock-evidence port: error widths for one reading of the installed time source, or
  a typed reason there are none, and never an instant. The interval is that reading less and plus
  its widths, used only where evidence read before and after the reading names one sample
  generation inside its stated coverage. Its test double, named as one and refused outside
  tests, follows the installed source and gives stated widths and faults. No production adapter
  is composed here (section 8a). Verify with unit tests of each fault giving no interval:
  missing, stale, unsynchronized, out of coverage, another generation, a step, a suspension, a
  reading earlier than one already given, and a source partly real and partly injected.
- [ ] 3b.2 The activation record: `P` taken only from a configured record whose environment,
  signing identity, contract version and digests equal the deployment's pins and whose `P` equals
  the bound of the pinned publication, supplied here through a port with the period that bound
  holds for. Any difference, in either direction for `P`, is no record. Verify with unit tests of
  each member differing, no record, no publication, and a period ending before `validUntil`.
- [ ] 3b.3 The comparisons, on the exact signed instants with no rounding and no leeway:
  `earliest - P >= readAt`, equality admitted; `latest + P < validUntil`, equality refused; and
  `readAt > latest + P` refused at once as a contradiction. Verify with unit tests at each
  boundary, one step either side, `P` applied to both.
- [ ] 3b.4 The bounded wait: only where the lower comparison alone fails, only for
  `readAt + P - earliest` on monotonic time, inside one deadline fixed at the request's arrival
  less its reserve, and never where the upper comparison could no longer hold. Afterwards a fresh
  interval is taken and everything is judged again, that the connection is still current
  included. The answer lives in that request's memory alone, and no lock or transaction is held.
  Verify with library-integration tests on stepped time: a fast answer admitted after its wait, a
  second short wait, a wait refused for the deadline and for `validUntil`, evidence lost and a
  connection ended during a wait, and a second request fetching its own answer.
- [ ] 3b.5 Verify the section: 3b.1–3b.4's suites pass (unit; library integration), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 3c. The record of negative readiness answers

Added 2026-12-23. Delivers the order that keeps an earlier `ready` from undoing a later negative,
and its conservative recovery (D3, "A later negative is not undone" and "Certification is
causal"). Service delta: the negative-record part of the requirement 3b names. Touches the
service's readiness domain modules and its store.

- [ ] 3c.1 Recording: a verified negative for exactly that payee and environment is stored before
  its request is answered, with or without clock evidence. One judged to contradict the bound,
  and an error with no signed endpoints, store nothing. A covered negative raises the upper bound
  to at least `readAt + P`; any other sets the unjudged mark; every recording advances the
  revision; neither the upper bound nor the greatest `readAt` ever falls; and only the creation
  of a record by a covered negative names a certifying qualification. Verify with
  library-integration tests on both engines of each, a period that covers `readAt` and not
  `latest`, a smaller corrected bound lowering nothing, and two payees and two environments kept
  apart.
- [ ] 3c.2 The final judgement, after any wait: a `ready` is used only where no record stands, or
  the record is unmarked, certified by the configured qualification, and `readAt - P` is strictly
  after the upper bound. The qualification compared is the evidence, the activation record and
  the bound together. Verify with library-integration tests on both engines of equality refused,
  an older `ready` finishing its wait after a negative was recorded, and no wait begun for it.
- [ ] 3c.3 Certification, only in that judgement and only with widths and a composed
  qualification: read the record, then take a fresh reading and widths, then write under the
  revision read the upper bound raised to the greatest of itself, `latest` and the greatest
  `readAt + P`, the mark cleared and the configured qualification. A lost write reads and samples
  again inside the deadline, and the `ready` that prompted it is refused. Verify with
  library-integration tests on both engines of a marked record and one certified by another
  qualification, each admitting only a later capture; a negative recorded between the read and
  the write never lost; a sample from before the read never used; and nothing written without
  widths.
- [ ] 3c.4 Verify the section: 3c.1–3c.3's suites pass (library integration on both engines), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 4. Admission, the start and the one redemption

Replanned 2026-12-23 against the reviewed design: 4.2's paid gate and outage answer.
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
- [ ] 4.2 The start: its bounds and refusals, paid starts refused `payments_not_issuable`
  unless consent, grant and readiness are all composed, readiness with its clock evidence and a
  matching activation record whose bound's period has not ended (section 3b), an introductions
  start depending on the consent alone; one consent request per connection under one id and
  origin, the consent's page compared with the signed document's, the device code issued here
  and kept only as a hash, and the user code relayed and never stored or logged. A repeat while
  pending answers a fresh device code only after the account service answered; the account
  service's `consent_requests_limited` is `429 starts_limited`, and its
  `consent_code_unavailable`, `storefront_connections_off` and `paid_connections_unavailable`
  are `503 storefront_connection_unavailable`, the earlier device code standing; past the
  consent request's bound with nothing committed it is `503`; and once decided it is answered
  as applied. Verify with application-integration tests on both engines of each, a repeated
  start sending the same consent request under its first id and origin, the account service
  silent and the earlier code still working, the global cap and rate calling the account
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

Replanned 2026-12-23 against the reviewed design: 4a.3 answers through sections 3b and 3c.
Delivers the remaining storefront routes (D3, D7, D10, D12). Service delta: "Installation,
replacement and disconnect follow the consumed contract", "Payout status fails closed on
anything but a verified ready answer", "A readiness answer is used only while clock evidence
proves it current", "The checks route is a claim that gates nothing",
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
- [ ] 4a.3 Payout status through the readiness port and the judgement of 3b and 3c: only a
  verified state of the payments service is relayed, with the signed `read_at` and a
  `valid_until` never later than its own; no answer is recorded or cached, the negative record
  apart; and it is answered whatever the grant's configuration has become. Verify with
  application-integration tests on both engines, the readiness port faked and the clock evidence
  its double: a stale, unverifiable, wrong-payee and absent answer, the account service's
  `payout_readiness_unavailable`, each kind of missing evidence, and an absent, mismatched or
  removed activation record, each refused `503 storefront_connection_unavailable` with no
  connection ended and no key revoked; an answer held for its wait and returned inside the
  deadline; a negative recorded before its answer; an introductions connection refused `409`; and
  a delivered connection answered after the grant's configuration is withdrawn. The fake port
  answers typed outcomes and signs no payments message.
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
  attempt; and that a `sealed`, `acknowledged` or `withdrawn` status always names its key id.
- [ ] 5.3 Verify the section: 5.1–5.2's suites pass (application integration through an HTTP
  client signing as the transfer signer, on both engines), replaying section 1a's delivery,
  status and fence vectors against the served routes, and `change-workflow run pre-commit
  serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 6. The recovery duty and the off switch

Delivers the one loop that finishes what the routes leave owed, and the switch that begins
nothing and still ends what is held (D8, D10, D17, D18). Service delta: "Switched off, the
service begins nothing and still ends what it holds", and the duty's part of the requirements
sections 3 and 3a deliver. Touches the service's duty and composition root.

- [ ] 6.1 The duty, a lifecycle loop with pause and an authenticated single step running the
  same handler (`implementation.md`, "Operator lifecycle controls"): the lapse, unconfirmed
  revocations, consent-state reads, owed reports and withdrawals with backoff, and interrupted
  retirements. Verify with application-integration tests on both engines, stepping the duty on
  held time: a lapse and an acknowledgement contending with one winner, destruction on an
  acknowledgement leaving keys live and any other revoking them, a silent account service
  ending nothing, an approval's expiry after delivery ending nothing, a live connection whose
  attempt the account service fenced ended by the next step, and a restart resuming each kind
  of owed work.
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
  document's, a payout answer and its refusal with no form for the clock evidence behind it, and
  the switched-off answers. The consent, delivery, fence and status forms refer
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
  each answer that proves nothing, `paid_connections_unavailable` among them, ending nothing and
  opening no other attempt, an unverifiable
  answer taken as silence, and a non-final report repeated.
- [ ] 9.3 Verify the section: 9.1–9.2's suites pass (contract; library integration on both
  engines), with one application-integration case of a paid connection from start to `verified`
  through the adapters and one of its replacement, and `change-workflow run pre-commit
  serve-storefront-connections` reports no failure.
  End-to-end: none, and none is owed (D15).

## 8a. Qualifying the clock evidence for paid readiness

Replanned 2026-12-23 against the reviewed design. Delivers the record that qualifies this
service's own clock evidence, and the production adapter over it (D3, D16). Service delta: "A
readiness answer is used only while clock evidence proves it current". The connection service
owns both. The section waits on no consumer's work; 8a.2's inequalities wait for Payments'
reviewed bound; and only section 10a waits for this section, sections 9a and 10 going on without
it. Its number is kept, though it follows section 9, because the change's records cite it.

- [ ] 8a.1 Evaluate candidate tools on disposable local Compose and Kubernetes installations
  made for it and removed after it, one qualified independently for a storefront's clock checks
  among them where there is one, reusing that effort where it fits. A qualification made
  elsewhere is not evidence for this service. This may run before the work that depends on it.
  Verify: each candidate, its version, the evidence it states and why it was kept or dropped
  are recorded in `clock-evidence-qualification.md`, a new file in this change's directory,
  which names no host, account or private system.
- [ ] 8a.2 The qualification gate. In the same file, for one named tool and version and each
  deployment kind, with this service's own image and process, record evidence that: each reading
  of the installed source gets widths from current evidence of one sample generation, read before
  and after it; the widths include truncation, drift and suspended time inside the coverage they
  state; the interval they give contains UTC; and lost synchronization, staleness, a generation
  mismatch, a clock step, a restart and a suspension are each detected and give no interval. Then
  compute D3's `w + 2P < V` and `w + 2P <= B` from the widest `w`, the measured request times and
  the reviewed `P`. Where no candidate qualifies, stop: the change returns to design before
  any new source is implemented. Where either inequality fails, stop: paid readiness is not
  composed, and the way out is a tighter qualification or a reviewed change of the client's
  budget, never a weaker comparison. Verify: each statement names its run and
  result, one offset measurement standing for none of them.
- [ ] 8a.3 The production adapter over the qualified tool, behind 3b.1's port: widths and
  coverage as qualified, every instant from the process's one source, and an injected or mixed
  source given none. It is composed nowhere yet. Verify with library-integration tests replaying
  the qualification's recorded evidence, each fault of 8a.2 among it, and the service starting on
  an injected source with paid readiness closed.
- [ ] 8a.4 Verify the section: 8a.3's suites pass (library integration), the record states every
  item of D16's qualification gate, and `change-workflow run pre-commit
  serve-storefront-connections` reports no failure.
  End-to-end: none; the evidence is 8a.2's record, and none is owed (D15).

## 9a. The payout readiness adapter

Replanned 2026-12-23 against the reviewed design. Delivers the adapter of the readiness port
(D3). Service delta: "Payout status fails closed on anything but a verified ready answer". Waits
for the payments service's reviewed publication of its signed, self-contained readiness answer,
and for section 9. Its tests run on the clock-evidence double, so it does not wait for section
8a; it composes nothing (section 10a).

- [ ] 9a.1 Alignment: vendor that publication under the service's `contract_data/` with its
  version and digest recorded, and confirm each term D3 requires of it: an answer verifiable
  without the request that fetched it, naming the payee, environment, state, `readAt` and
  `validUntil`; what the two instants are, each rounded down; both on every verdict, an error
  without them being none; a `ready` answer's `readAt` fixed before its evidence read and any
  other's after its last; `P`, its evidence and its period; the two comparisons, the refusal of a
  contradiction, and a wait on the original answer alone; the activation record, its owner,
  contents, withdrawal and confirmations; and an incompatible change made under a version this
  verifier refuses. Where one is missing or differs, stop: the gate is not met. Verify with a
  contract test of the digests and of the publication's own verification vectors.
- [ ] 9a.2 The adapter: the exact bytes taken from the relay and verified under the pinned
  payments signer for the connection's payee and environment; a version or form it does not know
  refused; only the published state names relayed; the publication's bound and period supplied to
  3b.2; and currency judged by sections 3b and 3c alone, with no comparison of its own. Verify
  with library-integration tests over the vendored vectors: each refused case answered `503
  storefront_connection_unavailable`, a relay whose own signature holds and whose content does
  not refused, a signed negative recorded, and an error without signed endpoints recording
  nothing.
- [ ] 9a.3 Verify the section: 9a.1–9a.2's suites pass (contract; library integration on both
  engines), with an application-integration case of payout status through the adapter and the
  clock-evidence double, and `change-workflow run pre-commit serve-storefront-connections`
  reports no failure.
  End-to-end: none, and none is owed (D15).

## 10. The chart, the Compose entry and the operator documents

Replanned 2026-12-23 against the reviewed design: 10.3 gains the activation record's holder's
duties. The section deploys the service with paid readiness closed and introductions available, and
waits for neither section 8a nor 10a. Delivers the service's deployment and its operator
procedures (D5, D14, D18, D19). Touches `helm/charts/storefront-connection-service/`,
`compose/storefront-connection.yml` and `docs/operator-handbook.md`.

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
  switching it off and what it goes on ending; reading a connection that stays `revoking` or
  `issuance_uncertain`; and the duties of the holder of Payments' activation record (D3):
  configuring one only for the pinned publication, and, when it is withdrawn, removing it,
  verifying that no instance still holds it and no request begun under it is in flight, only
  then confirming the closure, never restoring it, and taking a replacement only after its own
  review and the clock evidence's. It says that neither the account service's paid gate nor the
  off switch closes payout status. Verify the documented commands run as written against the
  Compose entry with synthetic keys.
- [ ] 10.4 Verify the section: 10.1–10.3's suites pass (static; chart render), and
  `change-workflow run pre-commit serve-storefront-connections` reports no failure.
  End-to-end: none; no lane deploys the service, and none is owed (D15).

## 10a. Composing paid readiness

Added 2026-12-23. Delivers actual paid readiness, a required outcome of the change (D3, D16):
closeout waits for it, and introductions never do. Service delta: "Payout status fails closed on
anything but a verified ready answer", "Only a paid connection receives the restricted payments
grant, delivered in a request" (the paid start). Waits for section 9a, section 8a, the
independent review of 8a's record, and Payments' reviewed activation record. Touches the
service's composition root, its chart and Compose entry, and the operator handbook.

- [ ] 10a.1 The review gate: confirm that 8a's record was independently reviewed, by a reader who
  did not write it, and that its tool, version, deployment kinds and bound are still those to be
  composed. A change of any, or a withdrawn activation record, reopens it, and the replacement
  activation has a review of its own. Without that recorded review, stop: nothing below starts.
  Verify: `clock-evidence-qualification.md` in the change's directory names the review, its
  result and the revision reviewed.
- [ ] 10a.2 Compose the clock-evidence adapter and the readiness adapter, so that a paid start is
  accepted only with consent, grant and readiness all composed and a matching activation record.
  The chart and the Compose entry give the process the evidence exactly as each deployment kind
  was qualified, and state no record and no `P`. Verify with application-integration tests on
  both engines, over synthetic keys and records: a paid start accepted; the same refused
  `payments_not_issuable` with each part missing in turn, an introductions start accepted every
  time; payout status closed once the record is removed; and a replacement record certifying
  every earlier negative before a `ready` is used. The chart's render tests and the Compose
  static test show the evidence wiring, and nothing where it is not configured.
- [ ] 10a.3 In `docs/operator-handbook.md`, "The storefront connection service", state how the
  clock evidence is kept current: the qualified tool, version and deployment kinds, and what
  reopens the review. Verify it against 8a's record.
- [ ] 10a.4 Verify the section: 10a.1–10a.3 hold (application integration on both engines; chart
  render; static), and `change-workflow run pre-commit serve-storefront-connections` reports no
  failure. Nothing is activated or operated: a real activation record is configured only by the
  operator, by the owner's separate decision.
  End-to-end: none; no lane runs the account service's or Payments' side, and none is owed (D15).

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
  - D1–D5, D8, D13, D17: the capability's new companion, an `architecture.md` beside
    that `spec.md`: the consent's two records, the delivery, its status and the fence, issuer
    recovery, the window and the one redemption, the reports and what each party decides, a
    readiness answer's currency, its negative record and why certification is causal, the
    seller-services trust and its scope against TUF, and the producer publication. Its row,
    naming both documents, in `openspec/specs/README.md`, "Capabilities".
  - D3, D5, D11, D14, D18, D19: a new `configuration.md` beside that `spec.md`, every setting of
    2.2 with its type, default and refusal, the payout deadline, the readiness pins, the
    activation record and the clock evidence's settings among them.
  - D15: a new `testing.md` beside that `spec.md`, the levels and doubles; and
    `docs/development/TESTING.md`, "Private Service Dependencies", the service's doubles.
  - D1, D2, D3, D14, D17–D19: `openspec/specs/marketplace-identity/spec.md` (the archive), and
    its `architecture.md`, "Account login and the account service": the consent and paid-grant
    wire, the order a first grant is judged in and its prerequisite, each hold and its proof,
    the first recorded cause, its two signers and two roles, and the vectors a service
    implements against.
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
  - D3's, D5's and D18's procedures are in the operator handbook (10.3, 10a.3).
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
