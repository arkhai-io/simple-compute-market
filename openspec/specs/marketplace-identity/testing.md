---
tags: [repository, testing]
---

# Testing marketplace identity

How this capability's tests exercise the identity boundary at each level
([`test-levels.md`](../../../docs/guidance/engineering/test-levels.md)).

## Marketplace Identity Verification

Identity tests follow the lowest-meaningful-level rule while exercising
the security boundary from canonical bytes through composed roles:

Scheme-neutral behavior is exercised from one shared fixture matrix under both
Ed25519 and EIP-191 rather than by maintaining parallel feature suites. Tests
specific to normalization and cryptographic dispatch stay with the identity
plugins; tests that require a wallet or chain stay with the explicitly selected
EVM adapter. Arkhai payment composition coverage uses
Ed25519 with every wallet and chain setting absent, while focused EIP-191
integration coverage proves that selecting that scheme or an EVM effect does
not change the common marketplace contract.

Buyer profile tests treat metadata, provider access, and run ownership as
separate boundaries. The deterministic matrix covers create/import/select,
strict permissions and symlink rejection, exact-provider failures, generated
secret cleanup, dual-proof rotation, retention blockers, restart, retirement,
and deletion without inspecting a secret through a second path.

Run-log migration is an atomic multi-artifact transformation: populated v1/v2
runs become version 3 with stable profile UUID and canonical principal, every
candidate validates before activation, and a failure after an earlier
replacement restores the profile store and all run logs. An unresolved durable
manifest must fail startup rather than admit mixed identity precedence.

Each `RERUN` declaration on a mutation is proven by the double-dispatch harness
(`request_replay.harness`), which each authority's integration suite drives
with one case per operation, at integration level, the lowest at which the real
handler and database exist: the request, then a later write to the same
resource, then the first request's exact retry, re-signed, through the real
admission core and application. The harness fails unless the domain state after
the retry, the replay table excluded, equals the state before it — the retry
undoes nothing the later write did — and the retry's answer is the route's
current answer. The interleaved write is what tests the declaration; a retry
straight after its request proves only idempotence. Where a route recognises an
applied request before a check that time, configuration or another system's
state can later fail, its case gains a variant whose retry follows that change,
as the registry's rotation retry follows its intent's expiry
(`core/registry/tests/integration/test_publisher_rotation.py`).

A completeness test per authority fails, naming the operation, when a `RERUN`
mutation has no case (`assert_complete`): the registry's beside its rotation
cases; `test_double_dispatch.py` in the provisioning service's, the API-credits
service's and the bare-metal storefront's integration suites;
`test_exact_retries.py` in the API-credit storefront's; and `kit/deal-servicing`'s
`test_route_double_dispatch.py` for the lifecycle route services. The VM
storefront reads its `RERUN` mutations from its application's route table and
maps each to the integration test running its case
(`domains/vms/storefront/tests/unit/test_double_dispatch_completeness.py`), the
kits' route services' cases held by their kits' suites.

The crash boundary of a `RECORDED` route is proven through the real core and
application on the API-credits service's `credits_key_adjust`
(`domains/apicredits/service/tests/integration/test_adjust_retries.py`), and
in both forms on the admission core's toy authority
(`kit/authenticated-requests/tests/integration/test_answers.py`):

- a crash after the domain write commits and before the outcome is recorded:
  the exact retry, after the lease has ended, is answered
  `exact_retry_outcome_unknown`, nothing is dispatched again, and the balance
  reflects the adjustment once;
- a handler outliving its lease period is renewed: its exact retry is answered
  in progress, and once the handler returns, a later retry receives the
  recorded outcome;
- a write raising after it commits is answered with a recorded signed 500, its
  exact retry receives the same answer with no second dispatch, and the balance
  reflects the adjustment once;
- a retry arriving while the handler holds its SQLite database's write lock is
  answered only after that handler's commit — `admission_unavailable` while the
  lock is held, then `exact_retry_outcome_unknown` — under both replay stores,
  and a read and a replacement write the caller then sends are not overtaken by
  the first attempt; the replay component proves the same order at library
  level (`tools/request-replay/tests/integration/test_conclusion_order.py`).

The core's suite also covers a reservation the store refuses (a signed 503,
nothing dispatched), a store refusing every renewal for a whole lease (the
lease's loss logged, then the outcome recorded once the store accepts writes),
and a recorded retry older than the retention (a signed 410).

- Identity-kit unit and conformance fixtures (`kit/identity/tests/unit`) cover
  strict Ed25519 and EIP-191 principal normalization, byte-identical version 3
  request and response vectors with and without a resource and with a query,
  field-by-field tamper rejection, the profile's one accepted spelling against
  the RFC 9421 library as an oracle, freshness on `created` and the origin,
  records and both evidence verifiers, version 2 vectors read only through the
  evidence verifiers, rotation intents signed as identical canonical bytes under
  both schemes, and dual-proof bounded rotation.
- The replay component's tests (`tools/request-replay/tests`) run every
  admission rule — exact retry, changed reuse, leasing, expiry, the sweep — on
  both stores over real SQLite files; the admission core's
  (`kit/authenticated-requests/tests`) cover each refusal row, the
  unmatched-request fallback, the public operation, the route inventory, and
  the lifespan sweep, in both forms.
- Authority integration tests use canonical typed clients against real
  applications and databases. They prove replay reservation precedes handler
  dispatch, exact principals and roles authorize, configured service-peer and
  site pins are enforced, signed responses are verified, and no body address,
  administrator key, private-key field, or missing-header fallback reaches a
  state mutation.
- Migration tests cover explicit buyer run-log migration and startup/readiness
  rejection of drift or mixed signature versions.
- Composition tests exercise an Ed25519 Arkhai payment path with wallet, chain,
  RPC, balance, and gas configuration absent, and separately prove that a
  selected EVM effect resolves and validates only its adapter-owned inputs.
- Configuration and artifact tests use secret canaries
  ([`repository-content.md`, "Published artifacts are checked with canaries"](../../../docs/guidance/engineering/repository-content.md#published-artifacts-are-checked-with-canaries))
  to reject private material in public models, persistence, logs, rendered
  ConfigMaps, arguments, images, wheels, manifests, and fixtures. Payment tests use the
  installed payments kit's generated wire models and never import the
  payments service implementation. How they obtain signed receipts is
  [`test-compatibility`'s "Payment Receipts in Tests"](../test-compatibility/testing.md#payment-receipts-in-tests).
- VM and API-credit plugin conformance uses the same selected-primary and
  retained-principal recovery fixtures. Discovery rejects any plugin missing
  `core.resolved-buyer-identity.v1` before command registration.
- Secret-canary scans
  ([`repository-content.md`, "Published artifacts are checked with canaries"](../../../docs/guidance/engineering/repository-content.md#published-artifacts-are-checked-with-canaries))
  include profile JSON, run-log JSONL, human/JSON CLI output, exceptions/reprs,
  generated buyer TOML, Compose/Helm renders, ConfigMaps, wheels, images, and
  evidence; the component holding a credential is the selected provider.
- A payment system scenario must cover publication, discovery, negotiation,
  approval, receipt-gated delivery, status, and recovery with Ed25519 and no
  wallet. Local controlled smoke evidence does not establish live ledger or
  physical access. Check readiness before a live run and report unavailable
  service or credential prerequisites rather than run against a down target.
