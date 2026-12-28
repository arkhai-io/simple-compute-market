# Introduction Custody Architecture

The [normative contract](spec.md) states what introduction custody holds and what it owes
every host. This document explains why one mechanism-neutral layer holds introduction
contacts, how its two packages, its schema and its store are shaped, why it encrypts through
Tink and binds what it binds, and how redaction, rotation, retention, held contacts, restore
redaction and its two workers fit together. A storefront's keyset and settings are custody's
[configuration](configuration.md); the keyed-encryption component it encrypts through is
[`keyset-aead`](../keyset-aead/architecture.md).

## One layer for every host

An introduction puts two parties into contact, and the contacts it reveals are the same kind
of data with the same exposure wherever they are held. So they are held by one layer, with one
protection, one retention rule and one set of operator procedures, rather than by each host
that makes introductions: two implementations of a security property drift apart, and each
needs its own proof.

Custody knows nothing of the host's domain. The host supplies each introduction's identifier,
its two parties' role labels and an optional opaque context, and custody interprets none of
them; who may reveal, read, end or delete an introduction is the host's to authorize. Custody
holds the record, its two contacts and their encryption, redaction, retention, early end, the
sweep, re-encryption, contacts held before an introduction exists, restore redaction, the
retention disclosure and the payload validator. It holds no delivery state ("What custody
does not hold" below).

The VM and bare-metal storefronts are the hosts that compose it, through contact exchange's
storefront runtime: `CustodyIntroductionStore` in `kit/contact-exchange-storefront` holds each introduction under its obligation reference,
the buyer's contact in slot `a` under the role `buyer` and the seller's in slot `b` under
`seller`, with the agreed introduction package as its context, and projects custody's records
onto contact exchange's own introduction record, so its wire reads as it does for any
introduction. Contact exchange keeps above custody what is settlement's: the Agreement and
obligation checks, the per-origin seller contact and the seller-side dispatch claim
([contact-exchange settlement](../contact-exchange-settlement/spec.md)).

Custody's requirements are a capability of their own rather than part of a settlement
mechanism's because each requirement sits with the party that enforces it: a host that settles
nothing still holds contacts under custody's rules, and a settlement capability would be no
authority over it.

## Two packages

Custody is two distributions, both kits of empty scope:

| Package | Distribution and import | Holds | Allowlist |
|---|---|---|---|
| `kit/introduction-custody` | `arkhai-kit-introduction-custody`, `market_introduction_custody` | The schema, the store, the keyset checks and per-key counts, the retention policy and disclosure, and the two workers | `arkhai-injected-time`, `arkhai-keyset-aead`, `arkhai-kit-introduction-custody-contracts`, `sqlalchemy` |
| `kit/introduction-custody-contracts` | `arkhai-kit-introduction-custody-contracts`, `market_introduction_custody_contracts` | The payload validator and its bounds, the role and context bounds, the canonical JSON custody writes, the retention disclosure's literals and the deleted outcome's code | none: the standard library alone |

Custody is in the foundation area of the kit layer
([`ARCHITECTURE.md`, "Kit areas"](../../../docs/development/ARCHITECTURE.md#kit-areas)) with an
empty scope, so any host may compose it whatever the mechanisms or domains it knows: a kit
holding the `contact-exchange.v1` scope could be composed only by a package whose scope names
that mechanism ([`package-layers.md`, "Scope"](../../../docs/guidance/repository/package-layers.md#scope)).
Its allowlist admits the time component, because reveal, hold and redaction times and the
retention cutoff are read from the process time source and never from the database
([injected time](../injected-time/spec.md)); the keyed-encryption component; its contracts; and
SQLAlchemy.

The contracts package exists so that a party that only sends contacts applies custody's own
validator without installing custody. Contact exchange's light kit, `kit/contact-exchange`,
builds its start request through it, so a buyer checks a contact before signing it with the
same function custody applies, and installs neither custody's store, SQLAlchemy nor Tink. A
light base with a `store` extra in one distribution would still install the store's code in
every buyer, and a validator kept in contact exchange, custody taking the bounds as a
parameter, would leave any other host to write a second one. The contracts package's empty
allowlist is what holds its lightness, read by `make check-architecture`
([`package-layers.md`, "Kind"](../../../docs/guidance/repository/package-layers.md#kind)).
`market_introduction_custody` re-exports none of the contracts, so each is imported from the
one place a sender can reach.

## The schema and the store

Custody owns its schema. Its two tables, `custody_introductions` and `custody_held_contacts`,
are SQLAlchemy Core `Table`s that the store builds its statements from, and the statements
creating them are custody's too, keyed by SQLAlchemy dialect name (`SCHEMA_STATEMENTS`,
`schema_statements`), because the constraints and triggers that make redaction one-way are
the database's half of the guarantee, written in each dialect's own SQL. SQLite and PostgreSQL
are the dialects custody ships, and `schema_statements` refuses any other, naming the dialects
it supports, rather than approximating one: a dialect without the triggers would hold contacts
with only the service's half of the guarantee. On PostgreSQL each trigger is a PL/pgSQL
function of the same name, run before each row, `IS NOT DISTINCT FROM` standing for SQLite's
`IS`, raising SQLSTATE `integrity_constraint_violation`, so the driver reports a refusal as
`IntegrityError`, as SQLite's `RAISE(ABORT)` is reported. No statement holds a colon, so a host
passes each to `exec_driver_sql` or SQLAlchemy's `text` alike. Custody's whole conformance suite
runs on each dialect, the PostgreSQL variant against the server `ARKHAI_TEST_POSTGRES_URL` names,
and the registry's PostgreSQL gate, `make test-registry-postgres` and its CI job, runs it there
with no variant skipped
([`TESTING.md`, "2. Integration Tests"](../../../docs/development/TESTING.md#2-integration-tests)).
SQLAlchemy
is the dialect layer a store over an execution port of custody's own would rebuild, and a
store port each host implements over its own tables would be the two implementations of a
security property the layer exists to remove.

The database refuses every change to an introduction it can tell is not one-way:

- `custody_introductions_one_way`, before each update, admits two changes and only on an
  unredacted row: redaction, both contacts set to NULL and `redacted_at` set, which happens
  once since a redacted row admits no update at all; and re-encryption, both contacts
  replaced by non-null ciphertexts whose five-byte key prefix (`KEY_PREFIX_BYTES`) differs
  from the one each replaces. The identifier, role labels, context, reveal time, promotion
  source and promoted slot never change.
- `custody_introductions_keep_unredacted` refuses deleting an unredacted row, which would
  erase both the contacts and the fact of the reveal and let the introduction be revealed
  again; a tombstone may be deleted.
- The table's checks hold an unredacted row to both contacts and a tombstone to neither, and
  `promoted_from` and `promoted_slot` to being set together or not at all.
- `custody_held_contacts_reencryption_only` admits no update to a held contact but a
  re-encryption under another key; a held contact, never revealed, may be deleted.

Every timestamp custody stores is UTC text of one fixed width (`TIMESTAMP_FORMAT`), so
eligibility compares timestamps as text, which the partial index over unredacted reveal times
serves.

Every store operation takes the caller's SQLAlchemy `Connection` and neither begins nor
commits a transaction, so it joins the host's: a host that ends an introduction and records its
own state change commits or rolls back both together. The operations that need no key —
`redact`, `end`, `discard`, `preview_restored` and `redact_restored` — are functions of the
connection alone, so a migration command runs them with no keyset mounted. The keyed
operations — `read`, `reveal`, `read_held`, `hold`, `promote`, `reencrypt` and
`reencrypt_held` — are methods of `IntroductionCustody`, which a host constructs once at startup
with the keyset it loaded and checked.

A host's migration chain creates custody's schema from custody's statements. On the
storefronts that is `INTRODUCTIONS_INTO_CUSTODY` in `kit/contact-exchange-storefront`, a
`market_schema_migrations` migration over `sqlite3` that runs `schema_statements("sqlite")`;
the same migration keeps every introduction an earlier storefront held in plaintext as a
tombstone, as [contact-exchange settlement](../contact-exchange-settlement/spec.md) requires of
an upgraded storefront, and drops the plaintext table. The storefront then opens a SQLAlchemy
engine over its existing SQLite file for custody alone (`open_custody_store`), its own tables
staying on `sqlite3`, and `CustodyIntroductionStore` runs each operation on a worker thread
off the event loop, one transaction per operation.

On the registry, an Alembic revision runs `schema_statements(<dialect>)` on SQLite or
PostgreSQL, refusing to downgrade, and the registry's own schema comparison leaves custody's
tables to custody; the registry composes custody on its own database
([buyer compute RFQs, "The registry as custody's host"](../buyer-compute-rfqs/architecture.md#the-registry-as-custodys-host)).
A host that must know whether an introduction is still live without a key reads it through
`is_unredacted`, a keyless SQL predicate custody exports, rather than naming custody's tables.

## Keyed encryption through Tink

Every contact is stored as Tink AEAD ciphertext, AES-256-GCM, under a keyset held outside the
database, and custody reaches Tink only through the standalone component `arkhai-keyset-aead`
(`tools/keyset-aead`). Custody needs three things of its encryption: a ciphertext bound to its
record and slot, so one moved elsewhere does not decrypt; rotation that loses no retained
contact; and, for rotation to be operable, a count of what each key still holds and a refusal
naming a key the keyset lacks. The last needs a key id in every ciphertext, which Tink's
output prefix carries and the component reads without decrypting. What the component adds to
Tink, and why it is generic infrastructure under `tools/` rather than part of custody, is
[`keyset-aead`'s architecture](../keyset-aead/architecture.md).

The alternatives each miss one of those needs:

- `kit/config`'s Fernet helper, `market_config.secret_at_rest`, and `MultiFernet` bind no
  associated data and name no key in a token. Sealing the associated data inside the plaintext
  builds the binding Fernet lacks, and per-key counts or a refusal naming a missing key could
  come only from trial-decrypting every row under every key.
- AES-GCM from `cryptography` under a keyring of custody's own is a library built where an
  existing one meets every requirement.
- `sqlalchemy-utils`' encrypted column types bind nothing per row and name no key.
- Encrypting the database file protects a stolen file but not a read through the running
  service, differs per host, and rotates only by re-keying the whole database.

Only a cleartext keyset is loaded: a keyset wrapped by a key management service would need a
loading path in the component and a master-key setting in every host.

## The record and what its ciphertexts are bound to

An introduction is one row with two slots, each a role label and a ciphertext (`role_a` and
`contact_a`, `role_b` and `contact_b`), under the host's identifier as its primary key, with
its context, reveal time, redaction time and promotion source. Introductions are pairwise: a
child table of contacts would admit any number of parties at the cost of a multi-row
redaction, more triggers and a blurred moment of reveal. The identifier is the host's, so a
host correlates an introduction with its own records, as contact exchange does by its
obligation reference, without a mapping table; and the columns name slots, not parties, so the
layer learns no host's roles. Role labels are non-blank and at most 64 characters, and the
context is a JSON object whose canonical JSON is at most 65,536 bytes, far above the context
contact exchange carries; both are checked on `reveal` and `promote`, and the role on `hold`,
before anything is written. The context is kept after redaction.

A slot's ciphertext is bound by associated data, the canonical JSON
`{"protocol": "arkhai.introduction-custody.v1", "introduction_id": …, "slot": "a"|"b",
"role": …}`, and a held contact's by `{"protocol": …, "held_id": …, "role": …,
"stage": "held"}`. A ciphertext copied into another introduction, the other slot of its own,
or a held contact fails to decrypt. The slot is bound and not only the role, because role
labels may repeat — the two parties of a symmetric introduction may share one — and requiring
distinct labels instead would make such a host invent labels to stand in for binding the slot.

Nothing that changes is bound. No expiry or window, since retention is a running policy
("Retention is one running policy" below) and a bound window would make a changed policy
leave contacts unreadable; no host identity, since hosts share no key; and no principal, since
custody stores none and authorization is the host's. The promotion source is not bound either:
it protects nothing secret, and the trigger keeps it fixed.

## Reveal and read

An introduction is revealed when it is persisted, with both contacts at once. A `reveal`
repeated with identical roles, contacts and context returns the stored introduction and writes
nothing; one that differs is refused (`IntroductionConflictError`); and a reveal of a redacted
introduction answers the deleted outcome (`IntroductionRedactedError`), since storing a fresh
pair would reveal it again. Ciphertexts are randomized, so a repeat is compared after
decryption. A host's exact retry therefore runs the operation again and needs no special case,
which is what lets contact exchange declare its introduction routes `RERUN` and record no
contact for replay.

A `read` has three results: `None` for an identifier never revealed; a `RevealedIntroduction`
with both contacts, either of which may be an empty contact, which the validator admits and
which is present rather than absent; and a `RedactedIntroduction`, the tombstone, with its
redaction time. Both contacts sit in one row redacted by one statement, so a read concurrent
with a redaction sees the whole introduction or the tombstone, never one contact.

## One deletion operation and the deleted outcome

`redact` is the one deletion operation: the sweep, a participant's end, an operator's deletion
and restore redaction all redact through it. It sets both contacts to NULL and the redaction
time in one statement and reports whether this call redacted, so a repeated deletion
converges. `end`, a participant's early end for both parties, redacts through it and returns
the tombstone; for an identifier never revealed it raises `IntroductionNotRevealedError` and
writes nothing, since before a reveal there is no contact access to end, and a tombstone written
then would let either party prevent the reveal.

The deleted outcome says when the contacts were deleted and never why: custody records only
`redacted_at`, and every host answers one code, `introduction_payloads_deleted`, with that
time. Expiry, early end, an operator's deletion and restore redaction read alike, because a
reason would tell one party that the other ended access early, a disclosure nothing weighs, and
would store a cause nothing reads.

## Rotation re-encrypts

The one-way guarantee is stated over decrypted contacts
([`persistence.md`, "An integrity guarantee over encrypted data is stated over its decrypted value"](../../../docs/guidance/engineering/persistence.md#an-integrity-guarantee-over-encrypted-data-is-stated-over-its-decrypted-value)):
a re-encryption under another key writes a different ciphertext for the same contact and is
not a change. The database enforces every part it can observe without the keyset, as the
triggers above do; custody's code enforces the part it cannot, that a re-encrypted or promoted
contact decrypts to the value it replaces, and offers no host a write over a stored contact.

An operator rotates by adding a key to the keyset and promoting it with Tinkey, then updating
the setting the host reads it from. `IntroductionRekey` then re-encrypts every unredacted
introduction and held contact not under the primary key, oldest first across both tables, at
most `REKEY_BATCH_LIMIT` per cycle, each in its own transaction so a cycle holds no write lock
for long. `reencrypt` and `reencrypt_held` use the component's verified re-encryption, which
decrypts the new ciphertext and compares it with the original before returning it, and write
only over the ciphertexts they were made from, so a redaction committed meanwhile wins.
`promote` verifies the contact it moves into a slot in the same way.

`key_holdings` counts the stored contacts each key holds by grouping ciphertexts by their key
prefix, decrypting nothing, and the re-encryption worker's status reports the primary key with
those counts, so an operator removes a key once nothing is stored under it. At startup a host
runs `load_keyset`, which refuses an absent or inadmissible keyset naming the setting and never
its value (`KeysetConfigurationError`), and `check_stored_keys`, which refuses a keyset lacking
a key some stored ciphertext names, naming the key ids (`MissingKeysError`): either would
otherwise leave contacts silently unreadable.

Rotation rewrites rows rather than retiring keys by retention, because a host with an
`indefinite` window could then never retire a key, and a compromised key could be answered only
by destroying every contact under it; a compromised key is answered by rotating. It runs online
because each re-encryption is one statement on one row, and stopping the writers buys nothing.

## Retention is one running policy

The retention window is an aggregate policy a host builds from its running configuration
(`RetentionPolicy`, a positive number of seconds or `indefinite`), never recorded per
introduction: an introduction is eligible once the time since its reveal reaches the window in
force when the sweep runs. A shortened window therefore applies to introductions already held,
and configuring a finite window is the operator's consent to delete past it. A cutoff fixed per
introduction at reveal would exempt exactly the introductions an operator shortening the policy
most needs removed. `indefinite` deletes nothing, and a host may refuse it by its own policy.

The disclosure, `retention_disclosure`, is
`{"window_seconds": …, "basis": "current_policy", "scope": "introduction_record"}`: the window,
`null` when indefinite; that it is current policy, which the operator may change, rather than a
promise; and that it governs custody's record, not copies a party's tooling or sinks already
hold. A host serves the same value before a party commits a contact and in the projection
carrying a reveal, from one running configuration, so the two cannot disagree.

## Held contacts

A held contact is one party's contact under a host-supplied `held_id` and role, held before an
introduction exists, for a host that collects one party's contact before it knows the other.
`hold` stores it; `discard` deletes it, leaving no tombstone since it was never revealed, and
converges when it is already gone; and `promote`, in the caller's transaction, re-encrypts the
held contact into a new introduction's slot under that slot's associated data, beside the other
party's contact, and deletes the held row. When each happens — a deadline, an expiry — is the
host's.

Holding and promoting repeat as `reveal` does, so a host's exact retry needs no special case.
A repeated `hold` with the same role and contact returns the held contact; a different one under
the same identifier is refused (`HeldContactConflictError`). An introduction a promotion created
records the held contact it came from, `promoted_from`, and the slot that contact filled,
`promoted_slot`; the trigger keeps both fixed and redaction keeps them. Once the held row is gone,
a repeated promotion is recognised by these, not by the other party's contact, roles and
context, which every party answering one request may share: otherwise a promotion of a
discarded held contact into an introduction another held contact filled would be reported as
its own. The slot is recorded because nothing else says which slot the held contact filled, and
a repeat naming the other slot, with the held party supplied as the other party, would otherwise
be returned as the original. The spec's "A contact can be held before its introduction exists"
enumerates every repeat's result.

Held contacts are custody's rather than a host's own table because re-encryption, its per-key
counts and startup refusal, and restore redaction must cover them; and they are a table of their
own rather than an introduction row with one slot filled, which would break "revealed when
persisted".

## Restore redaction

A restored backup undoes every redaction and discard made after it was taken, and the evidence
of an early end, an operator's deletion or a discard was in the database that was lost, so no
contact a restored database holds can be shown still eligible. `redact_restored` therefore
redacts every unredacted introduction and discards every held contact, through the one deletion
operation and in the caller's transaction, which a host may extend with its own changes, and
reports the counts (`RestoreRedaction`); `preview_restored` counts them and changes nothing.
Neither needs a key. Expiries need nothing here: the host's first sweep applies its current
window.

A host exposes it as a mode of its migration command, run on the restored database before the
service starts: on the storefronts, `market-storefront-migrate` and
`bare-metal-storefront-migrate` take `--redact-restored-introductions`, with `--preview`
printing the counts, through `redact_restored_introductions` in
`kit/contact-exchange-storefront`. A startup setting instead would take two restarts and, left
on, redact everything at every start; an administrator route on the running service would
reopen reads before it ran. The operator's procedure is the operator handbook's
["Redacting a restored backup"](../../../docs/operator-handbook.md#redacting-a-restored-backup).

## The workers

The sweep and re-encryption are framework-free workers, `IntroductionRetentionSweep` and
`IntroductionRekey`, sharing a base that is not part of custody's interface. Each owns a gate,
`pause`, `resume` and `is_at_gate`; a `run_cycle` under its own lock, which both its timer's
`timer_cycle` and an operator's step run, so the two never run together; a `preview` that writes
nothing; and a bounded `status`. A gate holds the timer at a cycle boundary and never cancels a
cycle, and a cycle's database work runs on a worker thread, each transaction on a connection of
its own from the host's engine. A sweep cycle redacts one batch of eligible introductions, at
most `SWEEP_BATCH_LIMIT`, oldest first, in one transaction, so a preview's introductions stay in
the next cycle's batch while they are unredacted. The sweep's status reports its gate, its last
cycle, the window and `oldest_overdue_seconds`, how long past the window the oldest unredacted
introduction is, or `null`; the re-encryption worker's reports its gate, its last cycle, the
primary key id and what each key holds.

At startup, after the keyset checks and before it serves introductions, a host runs the sweep's
`drain`, which runs `run_cycle` until a cycle redacts less than a full batch and reports how
overdue the oldest introduction was before it, which the host logs. A host down past the window
thus deletes what fell due meanwhile before any of it can be read. Overdue contacts are reported
in status and the startup log rather than by a warning past a configured age, a constant nothing
would read.

On the storefronts both workers are loops of the storefront loop controller, registered as
`introduction_retention` and `introduction_rekey` and stepped and previewed through the routes
`introduction-retention` and `introduction-rekey`, while contact exchange is composed
([market composition, "Storefront composition kit"](../market-composition/architecture.md#storefront-composition-kit)).
The controller owns its loops' timers, gates and locks, so a loop's step runs a worker's
`run_cycle` and its preview the worker's `preview`, through `kit/contact-exchange-storefront`'s
`custody_loops`, on a worker built when the step runs, under the window then configured; the
storefront's administrator status carries both workers' figures, read when asked, as
`introduction_custody`. Tests drive the workers through these same controls — pause, preview,
step and status — never by replacing a timer.

## What custody does not hold

Delivery state is not custody's. The seller-side dispatch claim, a row in
`contact_introduction_seller_dispatches` keyed by the obligation reference, which is custody's
introduction identifier, is contact exchange's, kept beside custody by
`kit/contact-exchange-storefront` ([introduction delivery, "The claim is its own table"](../introduction-delivery/architecture.md#the-claim-is-its-own-table)),
and an introduction's delivery event is `kit/delivery`'s. A claim in custody would put one
host's delivery concern into the neutral layer, which other hosts deliver nothing through.
Authorizing a caller, and when a held contact expires, stay the host's.

## Related contracts

- [Keyed encryption](../keyset-aead/spec.md)
- [Contact-exchange settlement](../contact-exchange-settlement/spec.md)
- [Introduction delivery](../introduction-delivery/spec.md)
- [Injected time](../injected-time/spec.md)
