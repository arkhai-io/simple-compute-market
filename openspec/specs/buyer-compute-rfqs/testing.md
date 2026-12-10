---
tags: [repository, testing]
---

# Testing buyer compute RFQs

How this capability's tests exercise RFQs at each level
([`test-levels.md`](../../../docs/guidance/engineering/test-levels.md)), and where each
proof sits. Where the levels run is
[`TESTING.md`](../../../docs/development/TESTING.md).

## The typed client is the contract

Every application-integration case drives the registry's served application, over its
migrated database, through its typed client (`RegistryClient`), signing as the role the
operation fixes
([`integration-tests.md`, "No raw calls: the typed client is the contract"](../../../docs/guidance/engineering/integration-tests.md#no-raw-calls-the-typed-client-is-the-contract)).
The RFQ routes are mounted for a test by the `rfqs_offered` fixture
(`core/registry/tests/integration/conftest.py`), as a registry started with RFQs on mounts
them, with introduction custody composed into the application without its timers, so every
RFQ route test runs against custody. A raw call remains only on a rejection path asserting a
status alone, such as an `If-Match` header on RFQ search, commented as such, and for the
administrator's API-key mint and revoke, which have no client method yet (an unowned row in
the change index). An `Authorization` header of another scheme, which the typed client never
sends, goes through a transport standing for an intermediary that sets it.

What the typed client cannot show is shown one level down: a case reading the owner's detail
or the administrator's read as the service answers it, every field included, since the
client's models drop a field they do not name, is library integration over the service
module.

## Account-granted writes

The RFQ writes are the routes granting to accounts, so
`core/registry/tests/integration/test_write_admission.py` proves the write rule through
`create_rfq` and `respond_to_rfq` with the typed client's certificate source, against the
composed registry with the write gate on and the account double's issuer pinned: a create
carrying a certificate and no key is created and its kept request record carries that
certificate; one with no grant raises `AdmissionRequiredError` with `accepts`
`("write_key", "account")`, nothing stored; a listing publication with a certificate and no
key is still refused with `("write_key",)`; a revoked or read-scoped key beside a certificate
is refused without falling back; a gated respond is admitted on an account, its consent
record naming the certificate's issuer and subject. The issuer-pinning cases — rotation, a
removed or unlisted key, the lifetime bound — run on the same route. The registry records no
grant, so a case shows `account` as the one grant that can admit a keyless gated write rather
than reading `granted_by`.

The CLI's explanation of an `admission_required` refusal is proven against the same composed
registry (`core/buyer/tests/integration/test_rfq_commands.py`): the buyer logged in through
the double, its certificate expired and the issuer unreachable, `market rfq create` exits 1
naming `write_key or account`, the issuer and `market login`, and nothing is stored.

## Races on both databases

Every race is library integration, two sessions against the service modules with a lock held
paused between them, because the served application runs its handlers on one event loop and
two client calls never interleave. Each shows the second session asking for the lock the
first holds and not taking it within a bounded wait while the first stays paused, then the
one outcome after the first commits:

- two creates at the open-RFQ cap, exactly one created (`test_rfqs.py`);
- a deadline move racing a close, the closed RFQ unchanged (`test_rfqs.py`);
- two responses from one respondent, exactly one pending, held by the partial unique index,
  and two responses to two RFQs at the pending cap (`test_rfq_responses.py`);
- selection racing withdrawal, dismissal and close, each settling once
  (`test_rfq_responses.py`);
- a takedown racing a selection (`test_rfq_takedown.py`).

The registry's integration suite runs each test on SQLite and on PostgreSQL through the
`dialect` fixture: the PostgreSQL variant carries the `postgresql` mark, skips with
`ARKHAI_TEST_POSTGRES_URL` unset and fails instead under `POSTGRES_REQUIRED=1`, and a case
reading what only SQLite has is marked `sqlite_only(reason=...)`. On PostgreSQL a cap race
contends the principal's lock stripe's row; on SQLite, the database's own write lock.
`make test-registry-postgres` and its CI job run every PostgreSQL variant, custody's store
tests among them, with none skipped.

## Workers under injected time

The workers are stepped only through their controls: a case sets the registry's injected time
through `POST /admin/time`, pauses a loop, and runs one cycle with `run-cycle`, reading the
outcome from `/admin/status` and the typed client — the deadline worker discarding a held
contact, the retention sweep's preview changing nothing, the purge waiting on an unredacted
introduction while `introduction_retention` is paused and catching up once it resumes, and
restarts with RFQs off and on redacting at and past the window
(`test_rfq_custody.py`, `test_rfq_takedown.py`). No test patches a worker.

## Exact retries

Each `RERUN` mutation runs through the request replay's double-dispatch harness: the request,
a later write to the same resource, then the request's exact retry, finding the later write
intact — a selection then the respondent's end, a selection retried after the deadline passed
and after the disclosure changed, and an introduction's end
(`test_rfq_responses.py`); `test_publisher_rotation.py`'s guard over `RERUN` routes names each.
Each `RECORDED` route's retry is answered from its recorded outcome (`test_rfqs.py`), and an
uncertain create and respond are resolved by their request IDs in the owners' lists.

## The lane

`e2e_buyer_rfq` (`e2e-tests/tests/e2e/roles/scenarios/vms/test_buyer_rfq.py`) runs in the VM
lane against `registry-b`: a buyer and two respondents each sign in through the account
double with `market login`; the buyer creates an RFQ from the CLI; a respondent finds it by
`region` and `start_from`, the note in no result; both respond, one with a partial count; the
buyer selects both; each pair reads the other's contact and the second respondent is refused
the first's introduction; the buyer closes the RFQ. Every party presents the stack's
write-scoped bootstrap key, so the lane's writes are granted by the key with each account's
certificate carried beside it: `registry-b` gates reads, so every request sends a key, and a
read-scoped key is refused a write rather than falling back to the account. The scenario
holds the lane registries' loops for the whole module, as every compute-lane module does
([test compatibility, "Lane time and the doubles' controls"](../test-compatibility/architecture.md#lane-time-and-the-doubles-controls));
it does not move registry time, and the RFQ's deadline and the introductions' window lie days
ahead of it. The local Helm release does not serve it.
