---
tags: [engineering, persistence]
---

# Persistence

How stored representations are kept readable, how long state kept for notification
or audit is retained, how an integrity guarantee over encrypted data is stated, how a
schema changes, and how a cutover of live records is made safely. How a migration runs at a deployment is
[Migrations](migrations.md).

## Accepted representations and application views

A persisted protocol document may be projected into a validated application view
without making that view the protocol evidence. The owner retains the canonical
bytes and verifies their outer identity and any nested result identity before
exposing typed fields. Publication, storage, and resolution preserve that original
document; clients match the requested digest before converting it. This keeps
defaults, omissions, explicit nulls, timestamp spelling, and other wire details
stable even when the application view evolves.

## A retained record stays readable

Compatibility applies while a retained record may still be read. A writer change
either preserves that representation or keeps a compatible reader through the
retention period. Deletion and tombstoning remain the owning component's explicit
lifecycle, and a form the reader never supported stays unsupported rather than being
inferred from a compatible encoding. No open record using a form does not establish
that its reader is unused: retained terminal evidence and recovery a client still
supports may require it. The rule calls for no inventory of every stored artifact,
nor for automatic measurement of when a reader retires.

A migration may take the place of a compatible reader: it rewrites each retained
record to the representation current writers produce, and the reader then serves
that representation alone. Two kinds of record are not rewritten. A record whose
identity or signature is taken over its bytes keeps those bytes, as "Accepted
representations and application views" asks, and a migration changes only the
application view stored beside them. A record its store cannot change, such as an
entry in an append-only ledger, keeps its reader, which is then a compatibility path
with a stated retirement ([Retiring compatibility](retiring-compatibility.md)).

## State kept for notification or audit is retained by time

State a service keeps to notify others or to audit what it did — the events it has
recorded, the delivery state of each, the statements it signed for a receiver — is
pruned by time, its retention configured per table rather than fixed in code, so
each table is kept as long as its own readers need. A table configured with no limit
keeps every row, the choice for records that are evidence a reader may need
indefinitely. A row still owed to someone — an event a destination has yet to
receive — is kept past its retention until it is no longer owed.

Retention never leaves a reference dangling: a row is pruned only after, or together
with, every retained row that points at it. An order's notification event and the
receipt it announces are an example: the receipt's own retention may be shorter, but
while the event is kept so is the receipt, so delivering the event always finds what
it names; the event's delivery records go with the event.

## An integrity guarantee over encrypted data is stated over its decrypted value

A guarantee that stored data does not change — a record written once, a value
changed at most once by an irreversible deletion — is stated over the value as its
readers decrypt it, not over its ciphertext, when the data is encrypted at rest. A
re-encryption under another key writes a different ciphertext for the same value,
and is not a change the guarantee forbids; stating the guarantee over ciphertexts
would forbid the rotation that keeps old keys retirable, or exempt every re-encrypted
row from it. The database enforces every part of the guarantee it can observe — which
columns never change, that a deleted value stays deleted, that a re-encryption keeps
every slot filled and changes the key it names — and the service enforces the part
the database cannot, that a rewritten ciphertext decrypts to the value it replaces,
by decrypting what it wrote and comparing it with the original before it commits.

For example, a table of customer notes is written once and later only deleted. Its
trigger refuses any update but one setting the note to null with a deletion time, or
one replacing a non-null ciphertext with another naming a different key; the
service's key rotation re-encrypts each note, decrypts the result, compares it with
the note it read, and writes only on a match.

## Schema changes

Schema changes are additive by default. A non-additive change uses expand and
contract across releases, unless an explicit contract lets the database be discarded
and rebuilt. Operational seeding driven by configuration belongs in runtime
initialization; a migration seeds only the deterministic system rows a new schema
constraint requires.

## Atomic cutovers of live records

A schema cutover that transfers ownership of live records between persistence models
treats each record and the external identities it carries — a provider's operation
id, say — as authoritative: it validates the complete candidate population and writes
the new records atomically before retiring the old table, and any unsafe ambiguity
rolls back the entire conversion.
