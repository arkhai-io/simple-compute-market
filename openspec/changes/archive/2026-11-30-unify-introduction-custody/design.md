# Design: unify-introduction-custody

## Context

`kit/contact-exchange` holds a contact-exchange deal's introduction in a storefront's SQLite
database: both contacts persist when the buyer starts the introduction, and never before. A
trigger admits no update to a revealed row but one-way redaction, which leaves a tombstone
with its deletion time. A sweep, which an operator can preview and step, redacts
introductions older than the retention window, read from the running configuration; the
window is disclosed before commitment and at reveal. Contacts are stored unencrypted, and
every reveal and read is also recorded in full in the storefront's replay records for exact
retry, which nothing bounds. Payload bounds are 16 entries, 64-character keys and
512-character values (`validate_contact_payload`). The kit owns its tables, triggers and
store (`migrations.py`, `store.py`); the storefronts inject only their accepted-state reads
and pass a database path. Delivery to each side's sinks is `introduction-delivery`'s, and
the seller-side dispatch is claimed at most once in `contact_introduction_seller_dispatches`.

The earlier RFQ implementation on `feat/buyer-compute-rfqs` (pull request #401) held RFQ
contacts in the registry with its own stack: AES-256-GCM with associated data and a keyring
mounted from a Secret, an offline rotation command, deletion in the transaction that ends
eligibility, a cutoff fixed per introduction at completion and bound into the associated
data, early end by either participant, a five-minute sweep with a one-hour target, a sweep
before admitting traffic, and a restore-redaction setting. It duplicated contact exchange's
payload bounds in `market_core.rfq.RfqContact`.

The review of that pull request on 2026-11-27 found the duplication and settled D1–D9. It
also found faults the shared layer must not carry forward: the keyring and rotation are
generic infrastructure built inside a market package; the sweep's timer is replaced in tests
by patching a class attribute, and its pause and step are reachable only in process; a
registry with no key file starts with contacts silently unavailable instead of refusing to
start; and the restore-redaction setting is documented as Secret configuration though it is
not secret.

Three facts of the current system shape what follows. The registry (`arkhai-core-registry`)
is a composition whose scope is empty, so the scope rule of
`docs/guidance/repository/package-layers.md` forbids it the contact-exchange mechanism kit.
The storefront chains run `market_schema_migrations` over `sqlite3`, while the registry's
chain is Alembic over SQLAlchemy on SQLite and PostgreSQL. And the newest release tag is
`marketplace-v0.4.0`, with the storefront chains' floor at marketplace 0.3.0, whose
storefronts already held the unencrypted table; the RFQ forms were never in a tagged
release.

One more fact bears on encryption. `kit/config` already holds an encryption-at-rest helper,
`market_config.secret_at_rest`: one Fernet key from the service's profile, no associated
data, no key id in a token, and nothing that re-encrypts. The compute provisioning service
stores a host's SSH key and each relay's admission token and grant keys with it, and after a
key change the operator handbook has every such secret submitted again. `harden-shared-relays`
(deferred) owns replacing that scheme with one that names each value's key, binds it to its
host and rotates without losing a secret, its gap (4).

## Decisions

D1–D9 were settled in the review of pull request #401 on 2026-11-27, D10–D28 in this
change's design discussion, and D29 and D30 when planning's return reopened it the same day.
D31 was settled in the triage of the second implementation round on 2026-11-30, and D32–D39
when that triage returned the change to design the same day.

### D1 — One custody layer for every introduction

One layer, introduction custody, holds introduction contacts for every host that makes
introductions: the storefronts' contact-exchange settlement now, and the registry's RFQs
when `add-buyer-compute-rfqs` composes it (D26). It holds the introduction record, its two
contacts, their encryption, redaction, retention, early end, the sweep, re-encryption,
contacts held before an introduction exists, restore redaction, the disclosure value and the
payload validator. It holds no delivery state (D20) and knows nothing of settlement or RFQs.
Contact-exchange settlement keeps its Agreement and obligation checks, its per-origin seller
contact and its seller-side dispatch claim above it; `add-buyer-compute-rfqs` adds the stage
before selection above it.

### D2 — Contacts are encrypted at rest

Every host encrypts contacts with authenticated encryption, with the key held outside the
database and rotatable without losing retained payloads (D12, D14, D19). Storefronts hold
the same kind of data with the same exposure as the registry, so they get the same
protection. No plaintext copy of a revealed contact stays beside the encrypted one: the
replay records hold none (D28), and an upgraded storefront holds none (D15).

### D3 — One-way redaction

A revealed introduction's contacts, decrypted, change at most once, by an irreversible
redaction; redaction is idempotent and atomic, and a read after it answers a stable deleted
outcome with the deletion time. What the guarantee protects is the decrypted value, so a
re-encryption of the same contact under another key (D14) is not a change. The database
enforces every part it can observe (D11); custody's service code enforces the part it cannot,
that a re-encrypted or promoted contact decrypts to the same value.

### D4 — Retention is one running policy

The retention window is an aggregate policy read from the host's running configuration,
never fixed per introduction: a shortened window applies to introductions already held, and
configuring a finite window is the operator's consent to delete past it. It is disclosed
before commitment and at reveal, as current policy rather than a promise (D23). Custody
allows an `indefinite` window; a host may refuse it by its own policy, as the registry will.

Rejected: a cutoff fixed at completion, which the RFQ stack used and bound into its
associated data. It exempts exactly the introductions an operator shortening the policy most
needs to remove.

### D5 — Either participant may end access

Either participant may end an introduction's contact access, for both, redacting it in the
same transaction through the one deletion operation that the sweep, an operator's deletion
and restore redaction also use. On the storefronts it is D27.

### D6 — The sweep

The sweep is a lifecycle worker an operator can pause, preview and step, which redacts
oldest first in bounded batches. It also runs before a host serves introductions after
downtime, and reports the age of overdue payloads (D17, D22).

### D7 — Restore redaction

An operator restoring a backup that predates later redactions can redact every contact whose
current eligibility cannot be established, before reads reopen (D18).

### D8 — One payload validator

Contact payloads are bounded by one validator: every service applies it to what it
receives, and every typed client applies it before sending, through the request models it
shares with the service (D24, D39).

### D9 — Delivery is unchanged but for the exact retry of a failed start

Each side delivers to its own configured sinks as `introduction-delivery` defines. An RFQ
participant's buyer CLI will deliver from its own process after a read; the registry
delivers nothing.

One rule of `introduction-delivery` changes with D28 (17 F1): an exact retry of a start
whose completion failed runs the start again and completes the reveal, as a new start
does, instead of answering its recorded 503. The rule it replaces rested only on every
route answering an exact replay with its recorded outcome, which a route declared `RERUN`
under the admission core no longer does. Dispatch stays at most once, held by the seller
dispatch claim, and completion stays the buyer's, by a start of its own.

### D10 — A mechanism-neutral kit and its own capability

Custody is a new kit, `kit/introduction-custody`: kit layer, empty scope, foundation area,
with a package allowlist of `arkhai-kit-introduction-custody-contracts` (D33),
`arkhai-keyset-aead` (D29), `arkhai-injected-time`, through which it reads the process time
source for `revealed_at`, retention and its workers (D13, D22), as the injected-time
capability requires of every production read, and `sqlalchemy`. Its
distribution is `arkhai-kit-introduction-custody`, imported as `market_introduction_custody`,
named as `kit/contact-exchange`'s `arkhai-kit-contact-exchange` and `market_contact_exchange`
are. Its requirements are a new capability, `introduction-custody`,
stated for any host. `contact-exchange-settlement` keeps settlement by introduction, and its
custody requirements reduce to the storefront holding its introductions in custody. Each
requirement sits with the party that enforces it, and `buyer-compute-rfqs` will cite custody
without citing a settlement mechanism.

Rejected:

- `kit/contact-exchange` as the layer. Its scope holds `contact-exchange.v1`, and the
  registry's scope is empty, so the scope rule forbids the edge, and no exception row may
  add an edge of that shape.
- The new kit with its requirements kept in `contact-exchange-settlement`. A settlement
  capability would be the authority over a registry that settles nothing; the layering
  allowed it, ownership did not.
- Keeping a registry stack of its own, which D1 removes.

### D11 — Custody owns its schema in both dialects and one store

Custody owns its tables as DDL for SQLite and PostgreSQL, including the one-way trigger in
each dialect (a `BEFORE UPDATE` trigger on SQLite, a PL/pgSQL trigger function on
PostgreSQL), and one store written in SQLAlchemy Core whose every operation takes the
caller's connection, so it joins the host's transaction: early end (D5) and the RFQ stage's
deletions (D16) need that. Each host's chain composes custody's statements: a
`market_schema_migrations` migration on the storefronts, an Alembic revision on the registry.
The storefronts open a SQLAlchemy engine over their existing SQLite file for custody alone;
their own tables stay on `sqlite3`.

The trigger admits on an introduction no update but redaction (both slots to NULL and the
redaction time set, once) and re-encryption (on an unredacted row, both slots stay non-null
and their key prefix changes); the identifier, roles, context, reveal time and promotion
source (D16) never change, and an unredacted row is never deleted. A held contact (D16) is never updated but by
re-encryption, and may be deleted.

This change ships the SQLite DDL and proves the store on SQLite. Statements are keyed by
dialect so the PostgreSQL DDL is an addition: `add-buyer-compute-rfqs` adds it, with the
PostgreSQL gate that proves it, when the registry first holds contacts (D26). Nothing ships
untested.

Rejected:

- A store over a small execution port of our own, without SQLAlchemy. It builds the dialect
  shim SQLAlchemy already is.
- A store port each host implements with its own tables and triggers. Two implementations of
  a security property, which D1 exists to remove.
- Database enforcement on SQLite only, with application checks on PostgreSQL. It
  contradicts D3 on the host where the operator is a party to neither side.

### D12 — Tink AEAD keysets

Contacts are encrypted with Tink AEAD (AES-256-GCM) under a keyset loaded from outside the
database. A ciphertext carries Tink's prefix naming its key, so rows written under retained
keys keep decrypting; associated data is passed on every call (D13). Only a cleartext keyset
is loaded; a KMS-wrapped keyset, which Tink supports as an optional extra, would need a
loading path in the component and a master-key setting in each host, and is not built here
(29 F2). Custody reaches Tink only
through the standalone keyed-encryption component (D29), and an operator edits a keyset with
Tink's own tool, Tinkey. No keyring, key-file format or ciphertext format is built here.

Custody's requirements differ from those of the secrets `market_config.secret_at_rest`
protects today: a ciphertext bound to its record and slot (D13), and rotation that loses no
payload and can count what each key still holds (D14). Fernet tokens carry neither associated
data nor a key id, so custody does not compose that helper; `harden-shared-relays` moves its
secrets onto custody's component (D30).

Rejected:

- AES-GCM from `cryptography` with a keyring of our own, the RFQ stack's design, even as a
  standalone `tools/` component. An existing library meets every requirement, so building
  one is not admitted.
- `MultiFernet`, or `kit/config`'s Fernet helper with the associated data sealed inside the
  plaintext and checked on decrypt. Either builds the binding Fernet lacks, and a Fernet token
  names no key, so D14's per-key counts and the refusal naming a missing key could come only
  from trial-decrypting every row under every key.
- `sqlalchemy-utils`' encrypted column types, which bind nothing per row and name no key, and
  the AWS Encryption SDK's raw AES keyrings, which bind an encryption context but need a
  keyring of our own to hold their keys.
- Encrypting the database file. It protects a stolen file but not a read through the running
  service, differs per host, and rotates only by re-keying the whole database.

### D13 — One row per introduction, two slots, a host-supplied identifier

```text
custody_introductions
  introduction_id  opaque, host-supplied primary key (contact exchange: obligation_ref)
  role_a, contact_a  host's role label and Tink ciphertext; NULL once redacted
  role_b, contact_b
  context          opaque, non-secret, bounded JSON; kept after redaction
  revealed_at      from the process time source; drives retention
  redacted_at
  promoted_from    the held_id a promotion created it from (D16); NULL when revealed
                   directly; kept after redaction
  promoted_slot    the slot, "a" or "b", the held contact filled (D16, 38 F2); set
                   exactly when promoted_from is; kept after redaction
```

A slot's associated data is the canonical JSON
`{"protocol": "arkhai.introduction-custody.v1", "introduction_id": …, "slot": "a"|"b",
"role": …}`. A ciphertext moved to another row or slot fails to decrypt, whatever role
labels the host supplied: the slot is bound because labels may repeat, as two parties of
a symmetric introduction may share one (17 F2). Nothing that changes is bound: no
expiry and no window, which D4 needs; no host identity, since hosts share no key; and no
principal, since custody stores none. Authorization stays the host's. Redaction is one
statement, and the row remains as the tombstone. Contact exchange maps its roles to the
existing buyer and seller projection, so its wire is unchanged.

Custody's `reveal` keeps today's idempotency: an identical re-reveal returns the stored
record, a different one is refused, and a reveal of a redacted introduction answers the
deleted outcome. Ciphertexts are randomized, so custody compares decrypted values. A
`read` has three results: absent, for an identifier never revealed; revealed, with both
slots, either of which may be an empty contact, which the validator admits (D24) and which
is not absence; and redacted, with its redaction time (17 F4). Role labels are non-blank
strings of at most 64 characters, and the context is a JSON object whose canonical JSON is
at most 65,536 bytes in UTF-8, far above anything contact exchange's agreed introduction
context carries — its option and listing identifiers, profile, a channel of at most 128
characters and terms of at most 4,000 — since nothing bounds that context today; both are
checked on `reveal`, `hold` and `promote`, before anything is written. The D15 migration
copies stored contexts as they are, since it reveals nothing.

Rejected:

- Requiring the two role labels to differ, with the associated data left as it was (17 F2).
  It narrows the neutral interface, making a host with symmetric parties invent labels, to
  stand in for binding the slot itself.
- An introduction row with a child table of contacts. It admits any number of parties at the
  cost of a multi-row redaction, three triggers per dialect and a blurred moment of reveal;
  introductions are pairwise.
- Identifiers custody generates, which would need a mapping in every host and lose the
  `obligation_ref` correlation.
- Domain-named columns, which teach the layer settlement and RFQ roles.

### D14 — Rotation re-encrypts; the one-way rule is over decrypted values

An operator rotates by adding a key to the keyset and making it primary, with Tinkey's
`add-key` and `promote-key` (D29), and updating the Secret the host reads it from. A custody worker,
`introduction-rekey`, then re-encrypts unredacted contacts and held contacts not under the
primary key, in bounded batches, oldest first, with the same pause, preview and step as the
sweep (D17). Custody's single re-encryption operation uses the component's verified
re-encryption, which decrypts, encrypts under the primary key, decrypts the result and
compares it with the original, and commits only what that returns; no host is given a write
over a stored contact. Each host's status reports the unredacted contacts each key holds,
counted from the key id the component reads from each stored ciphertext's prefix, and a key
is removable once its count is zero. A host refuses to start when a
stored ciphertext names a key missing from its keyset, naming the key ids. A compromised key
is answered by rotating.

Rejected:

- Rotation that never rewrites a row, retiring keys by retention and answering compromise by
  redacting every introduction under the key. It leaves an `indefinite` storefront unable to
  retire a key and destroys custody's copy on a compromise.
- An offline rotation command with the writers stopped, the RFQ stack's. Custody's updates
  are single statements, and downtime buys nothing.
- A keyed commitment to each contact, checked on every read, to catch a bug in custody's own
  code rewriting a contact under a new key. It is a guard no test could trigger without
  writing the bug.

### D15 — Upgraded storefronts redact pre-upgrade contacts

One storefront migration, needing no key, creates custody's tables, copies every
`contact_introductions` row into `custody_introductions` as a tombstone — contact slots
NULL, roles `buyer` and `seller`, `revealed_at` from `created_at`, `redacted_at` from the
row's deletion time or else the migration's, `context` from `introduction_package` — and
drops the old table and its triggers. A start or read of a pre-upgrade introduction answers
the deleted outcome, so nothing is revealed twice, and the obligation stays settled. The
seller-side dispatch claim table is untouched (D20). Both parties already hold the reveal and
any copies their sinks delivered, and the disclosure states the operator may remove a
payload at any time. The release read is `marketplace-v0.4.0`, with the chains' floor at
marketplace 0.3.0; both carry the plaintext table, and the migration serves both.

The old table is dropped in the same migration: an older image refuses a migrated database
as ahead, and no two versions share a database, so no reader needs it.

Rejected:

- Encrypting existing rows at the first startup with the key. It keeps re-reads of recent
  introductions at the price of a compatibility path, its retirement row, a refusal in a
  later release, and plaintext on disk until first start.
- An operator command that encrypts before the new image starts. The same path, with a
  procedure added to every upgrade.
- Reading plaintext rows until they age out. It contradicts D2 for the data already held, and
  its retirement cannot be checked when a release is prepared.

### D16 — Held contacts for a stage before selection

Custody holds a single contact before any introduction exists, for the RFQ stage before
selection:

```text
custody_held_contacts
  held_id   opaque, host-supplied primary key (the registry: the response id)
  role      host's role label, e.g. "respondent"
  contact   Tink ciphertext, associated data {protocol, held_id, role, "stage": "held"}
  held_at
```

Its operations, each on the caller's connection, are `hold`; `discard`, which deletes the
row (a held contact was never revealed, so leaves no tombstone) and converges when it is
already gone; and `promote`, which in one transaction re-encrypts the held contact into a new
introduction's slot, under that slot's associated data (D13), beside the other party's
contact and deletes the held row, custody holding plaintext equality across it.

Their repeats follow `reveal`'s idempotency (17 F4), so a host's exact retry, which runs
the operation again, needs no special case:

- `hold` repeated with the same role and contact returns the held contact and writes
  nothing; with a different role or contact under the same identifier it is refused, and
  the held contact is unchanged.
- A promotion records its source: the introduction it creates carries the held contact's
  `held_id` as `promoted_from`, which never changes and outlives redaction (D13), so a
  repeat is recognised by the held contact it names, not by fields every respondent to one
  request shares (29 F1). It is not bound into the associated data: it protects nothing
  secret, and the trigger keeps it fixed.
- A promotion records its slot too, as `promoted_slot` beside `promoted_from`, fixed and
  kept after redaction alike (38 F2). Once the held row is gone nothing else says which
  slot the held contact filled, so without it a repeat naming the other slot, with the held
  party supplied as the other party, would find that party opposite and be returned as the
  original.
- `promote` whose held contact is gone converges when the target introduction exists
  unredacted, was promoted from the same `held_id` into the same slot, and has the same
  other party's contact, roles and context, returning it; answers the deleted outcome when that introduction is
  redacted and was promoted from the same `held_id`; is refused as conflicting when the
  target was revealed directly or promoted from another `held_id`, redacted or not, or,
  unredacted, was promoted into the other slot or holds another party's contact, roles or
  context; and is refused as not held when no introduction exists either. Each refusal writes nothing.
- `promote` whose held contact remains but whose target introduction already exists is
  refused, and changes nothing.

The host owns when each happens: deadlines and expiry
are the RFQ change's, so a deadline the buyer moves needs nothing from custody. Held contacts
are covered by re-encryption, its per-key count and startup refusal, and by restore
redaction.

Rejected:

- A typed refusal for every repeated or absent case, leaving retries to the host's own
  rows (17 F4). Sound, since those rows commit with custody's, but it gives custody two
  creating operations with different repeat rules and gives every re-run
  selection retry a special case in the host.
- A typed not-held refusal whenever the held contact is gone, the host recovering a
  completed selection from its own selection row (29 F1). It keeps the schema a column
  smaller, but is the narrower half of the alternative above, with the same costs.
- Slot provenance kept by the host, or a slot custody fixes for every held contact, in
  place of `promoted_slot` (38 F2). The first moves part of custody's repeat rule into
  every host, as the rejected host-side recovery above would; the second narrows the
  interface, every host mapping its roles to custody's slot.
- A repeat recognised by the other party's contact, roles and context alone, as this
  design first had it (29 F1). Every respondent to one request shares them, so a promotion
  of a discarded held contact into a target another held contact filled would be reported
  as its own.
- A held contact as an introduction row with one slot filled. It breaks "revealed when
  persisted" and needs a third trigger state.
- Encryption primitives only, with the registry storing pending contacts in its own table. A
  second custody stack, invisible to re-encryption and restore redaction.
- Deferring held contacts to the RFQ change. Re-encryption and restore redaction would be
  designed without the rows they must cover.

### D17 — Custody's loops are pausable workers

The sweep and re-encryption are framework-free workers, `IntroductionRetentionSweep` and
`IntroductionRekey`, on the compute provisioning service's pattern: each owns its gate
(`pause`, `resume`, `is_at_gate`), a `run_cycle` under its own lock that both the timer and an
operator's step run, a `preview` that writes nothing, and a bounded `status`. A gate holds at
a cycle boundary and never cancels a cycle. On the storefronts each registers with the
storefront loop controller, which runs its timer with its gate and wait injected, as the
retention sweep does today. On the registry, `add-buyer-compute-rfqs` runs them on their own
timers and binds `/admin/lifecycle/<loop>/pause|resume|run-cycle|preview` behind the
registry's administrator key, reporting both loops on its status. Tests drive the workers
through these controls, never by patching a timer.

Rejected:

- A shared loop controller component under `tools/` used by the registry alone. No shared
  controller exists outside the storefronts, and this would start one half-way.
- Extracting the storefront controller and moving every host onto it here. The right end
  state for that pattern, but a large unification in another subsystem.
- A controller local to the registry, which places generic code in a service.
- Scheduled external commands. A SQLite registry is a single writer, and Compose stacks have
  no scheduler.

### D18 — Restore redaction is a mode of each host's migration command

Custody's `redact_restored` redacts, in the caller's transaction, every unredacted
introduction and discards every held contact through the one deletion operation, and reports
the counts. A restore undoes every redaction made after the backup, and the evidence of an
early end, an operator's deletion or a discard is in the database that was lost, so every
contact the restored database holds is one whose eligibility cannot be established;
expiries need nothing, since the first sweep applies the current window. A host may add its
own state changes in the same transaction.

Each host's migration command gains `--redact-restored-introductions`, with `--preview`
printing the counts and changing nothing. It reads only the database location and log
level, and needs no key. The operator handbook's restore procedure becomes: restore, run the
command's `--check`, run the redaction, then start. In this change the storefronts'
commands, `market-storefront-migrate` and `bare-metal-storefront-migrate`, carry it;
`registry-migrate` carries it with the registry's composition. No setting is involved.

Rejected:

- A non-secret startup setting, the RFQ stack's approach. Two restarts, and a setting left on
  redacts everything at every start.
- An admin route on the running service, which reopens reads before it runs.
- A separate command per host. The same behaviour at three new entry points.

### D19 — The storefront's key and its settings

```toml
# storefront.secrets.toml, the Secret overlay
[introduction_custody]
keyset = '''{"primaryKeyId": 2208112954, "key": [ … ]}'''

# storefront.toml
[introduction_custody]
rekey_interval_seconds = 3600

[Settlement.contact]
retention_seconds = 2592000
retention_sweep_interval_seconds = 3600
```

Custody is composed under the condition the retention sweep is composed today. A storefront
composing it refuses to start with no keyset or a malformed one, and with a keyset missing a
key a stored ciphertext names, naming the setting or the key ids. The retention keys keep
their names and meaning. The storefront charts' values schemas gain the overlay field through
`kit/config`'s generator. The keyset in every stack this repository runs is a committed
public development value, the case `configuration.md` gives for a stack run unattended from
a clean checkout: each storefront's Secret overlay under `dev-env/identities/` is one file
that the lanes, which run unattended, and the full local stack both mount
(`compose.vms-local.yml`, `compose.bare-metal-local.yml`, layered under each lane), and the
local cluster's topology script writes the same keyset into the storefronts' Secrets. Those
keysets are generated once with Tink's Python API and committed. No
storefront stack reads a gitignored copy of its overlay, so no `.example` and no generating
target are added; a stack that comes to take its own copy follows `configuration.md` then.
The registry's form, a keyset file its profile names, is its own precedent, applied by
`add-buyer-compute-rfqs`.

Rejected: a public path to a keyset file mounted from the Secret on the storefronts, a second
channel beside the overlay the storefronts already use for secrets.

### D20 — The seller-side dispatch claim stays with contact exchange

`contact_introduction_seller_dispatches` stays `kit/contact-exchange`'s, in the storefront
chain, keyed by `obligation_ref`, which is custody's `introduction_id`. Custody holds no
delivery state: `DeliveryEvent` is `kit/delivery`'s, the contact-exchange kit takes no
delivery dependency, and the registry delivers nothing.

Rejected: an optional claim in custody, a delivery concern of one host in the neutral layer.

### D21 — The deleted outcome states when, not why

Every host answers the existing outcome, `{"code": "introduction_payloads_deleted",
"payloads_deleted_at": …}`. Expiry, early end, an operator's deletion and restore redaction
read alike, and custody records only `redacted_at`.

Rejected: an additive `reason`. It would tell one party the other ended access early, a
disclosure no requirement weighs, and store a cause nothing reads.

### D22 — The startup sweep and overdue reporting

At startup, after the key checks, each host runs the sweep worker's own `run_cycle` until no
eligible introduction remains, before it serves introductions; on the storefronts, in the
composition's startup before the server accepts requests. The sweep worker's status reports
`oldest_overdue_seconds` — the age past the window of the oldest unredacted introduction, or
`null` — and the last cycle's count, and the startup logs the same figure.

Rejected: a warning or operator event past a configured age, a constant nothing reads today;
it can become an event kind when an operator needs paging.

### D23 — The disclosure value is custody's

Custody owns the disclosure value, `{"window_seconds", "basis": "current_policy", "scope":
"introduction_record"}`. Every host serves it before a party commits a contact and at reveal,
from one running configuration; the storefronts serve it as today. Where the registry serves
it, and how it covers held contacts, which a respondent commits when responding, is
`add-buyer-compute-rfqs`'s, with the registry's composition; its public descriptor is the
nearest precedent.

### D24 — One payload validator, in custody

`validate_contact_payload` moves to custody with the rules a release has shipped: at most 16
entries, keys of 1 to 64 characters, values non-blank and at most 512 characters. It sits in
custody's contracts package (D33), so a party that only sends contacts applies it without
custody's store. Custody applies it on `reveal` and `hold`; contact exchange's configuration,
its start route's request model and, through that model, its typed buyer client call it
(D39). `market_core.rfq.RfqContact` does not carry forward.

Rejected: the RFQ branch's stricter refusal of blank keys, which would refuse a
configuration 0.4.0 accepted for no stated harm.

### D25 — Implementation cadence

Two rounds, the component and the kit reviewed before anything adopts them:

- Round 1, two sessions: first, `tools/keyset-aead` (D29) — the component, its capability,
  its structure test, its root test target, its published-package row and release unit, and
  its README as its published interface; second, `kit/introduction-custody` on it — the
  SQLite schema and trigger, the Core store (`reveal`, `read`, `redact`, `end`, `hold`,
  `discard`, `promote`, per-key counts, `redact_restored`), the keyset setting and startup
  checks, the validator, the disclosure value, the two workers, and the conformance suite.
- Round 2, two sessions: first, `kit/contact-exchange` onto custody — its asynchronous
  adapter for the storefronts, the D15 migration, the D27 route, client and buyer command,
  the route service's exact retry running again (D28), the dispatch claim untouched; second, both storefronts' wiring — keyset settings and
  refusals, the startup sweep, `introduction-rekey` registration, the migration-command mode,
  the credential-capable routes and the D28 migration, the charts' values schemas, and the
  lane and local keysets — closing with the integration and lane scenarios. The storefronts
  pin `kit/contact-exchange` exactly, so the first session keeps their composition working
  until the second switches them over.

D31–D39 add a third round, implemented in four sessions sized to finish without compacting,
then one implementation review and validation of the round before closeout (D38).

### D26 — The registry composes custody with RFQs

This change delivers the kit and composes it into the VM and bare-metal storefronts. The
`introduction-custody` specification states what every host must do, and
`add-buyer-compute-rfqs` composes custody into the registry when the registry first holds
contacts, implementing the registry's form of D17, D18, D19 and D23 and the PostgreSQL
dialect (D11). The change index records the move in that change's row.

Rejected:

- Composing the registry here. Every registry deployment would need a keyset, a disclosure
  and admin routes for custody holding nothing, or an enabling switch RFQs would replace.
- Composing only the registry's schema here, which proves nothing and splits one host's
  composition across two changes.

### D27 — Early end on the storefronts

A signed operation, `introduction_end`, sits beside start and read in contact exchange's
route contract and admits the Agreement's buyer and seller principals. It calls custody's
`end`, which redacts through the one deletion operation, and answers the deleted outcome; a
repeat converges. The buyer ends access with `introduction end`, a command in the
mechanism's buyer command group; the seller's side remains the operator's deletion of one
introduction, since the storefront is the seller's. The route and command are additive.

Ending an introduction never revealed is refused with a stable not-revealed answer and
persists nothing (17 F4): D5 ends contact access, and before a reveal there is none.

Rejected:

- Ending a buyer's access only by asking the seller's operator, which fails D5.
- Ending an unrevealed introduction by writing a tombstone (17 F4). It would let either
  party prevent a reveal before it happens, a policy beyond this change.

### D28 — Introduction routes record no contact for exact retry

Introduction start, read and end are declared `RERUN` on both storefronts, under the
admission core every authority authenticates through (`kit/authenticated-requests`): an
exact retry runs again under current authorization and nothing records its body, so no
contact is kept for replay, and after a redaction a retry answers the deleted outcome rather
than replaying a contact. The operator's deletion of one introduction stays `RECORDED`. A
response the system can re-derive from a record it protects from modification gains nothing
from being recorded for replay: a retry cannot differ from running the request again.

Every exact retry runs again, whatever its first attempt answered (17 F1). A retried start
resumes: custody's identical reveal returns the stored record, completion is idempotent, and
the seller dispatch claim, already taken, dispatches nothing; a start whose completion failed
is completed by its exact retry, which amends `introduction-delivery` (D9). The kit's route
service answers no recorded outcome of its own: `IntroductionRouteService._replay` is
removed.

Rejected (17 F1): replaying a recorded refusal, the failed start's 503 among them, while
running a recorded reveal again. It keeps `introduction-delivery`'s rule at the cost of a
start route that resumes one mutation and replays another, an exception to the identity
rule for a case a retry can complete.

As first settled, D28 declared these routes in each storefront's map of credential-capable
routes and added a storefront migration stripping contacts from the reveals already recorded
in the version 2 replay table. The merge of `dev` at `54c42b687` brought
`redesign-authenticated-requests`' admission core, which declares every route `RERUN` or
`RECORDED` and drops that table, so both were replaced by the `RERUN` declarations; the
outcome D28 settled is unchanged.

### D29 — Keyed encryption is a standalone component, and Tinkey edits keysets

Custody's keyed encryption is generic infrastructure, not specific to the market, so it is a
standalone component under `tools/`, as `package-layers.md` and `implementation.md`'s
"Generic infrastructure is a standalone component" place such work: `tools/keyset-aead`,
published as `arkhai-keyset-aead`, imported as `keyset_aead`, with its own capability,
`keyset-aead`. It depends on `tink` alone, names no market concept, carries its own licence,
semantic version and structure test, and can be lifted into a repository of its own as it
stands; `tools/injected-time` is the precedent. Custody consumes it as a wheel.

```python
from keyset_aead import Keyset, KeysetError, DecryptionError

keyset = Keyset.load(text)            # refuses a non-AEAD keyset, a RAW-prefix key, no enabled primary
token = keyset.encrypt(b"...", associated_data=b'{"protocol": ...}')
keyset.decrypt(token, associated_data=...)      # DecryptionError: moved, forged or unknown key
keyset.key_id_of(token) -> int                  # from Tink's prefix, without decrypting
keyset.primary_key_id -> int; keyset.key_ids -> frozenset[int]
keyset.reencrypt(token, associated_data) -> bytes | None  # None when under the primary; verifies equality
```

The component holds what Tink's Python package leaves to its user: reading a ciphertext's key
id from its prefix, whose helper Tink keeps private; refusing a keyset that is not
AES-256-GCM AEAD, has no enabled primary, or holds a `RAW`-prefix key whose ciphertexts would
name no key; verified re-encryption (D14); and errors that name the problem and never key
material. What is the market's stays in custody: the associated-data layout (D13), the
tables, the workers, the per-key counts over its own rows, and the startup refusal naming its
setting. An operator generates, adds and promotes keys with Tinkey, Tink's own tool, so no
keyset-editing command is built; tests that rotate build keysets with Tink's own helpers.

Rejected:

- The Tink wrapper inside `kit/introduction-custody`. Generic infrastructure in a market
  package, the fault the review of pull request #401 found in the RFQ stack, and out of
  provisioning's reach without an extraction.
- A keyset module in `kit/config` beside the Fernet helper. Encryption at rest is a
  persistence concern, not configuration; it would also give the registry, which does not
  depend on `kit/config`, `dynaconf`, `eth-account` and `arkhai-kit-settlement-runtime`, and
  give Tink to every one of `kit/config`'s dependents, the buyers among them.
- A new foundation kit for keyed encryption. A kit is a market package, which the
  standalone-component rule excludes for generic infrastructure however few packages use it.
- The component in a repository of its own now. Every fix during this change would need a
  release and a cross-repository pin; `tools/` holds it ready to lift when a second
  repository consumes it.
- A keyset-editing command of our own (`generate`, `add-key`, `promote`, `list`). Tinkey
  exists and does it; rotation is rare, and a JVM on the operator's machine is its only cost.
- Moving provisioning onto the component here. A conversion of values released in marketplace
  0.4.0 and a second subsystem, which is `harden-shared-relays`' gap (4), none of whose
  triggers has fired (D30).

### D30 — `secret_at_rest` is recorded as superseded, retired by `harden-shared-relays`

The repository has two encryption-at-rest components until `harden-shared-relays` runs:
custody's keyed component and `kit/config`'s Fernet helper. That change's row records that its
keyed scheme for provisioning's secrets is `arkhai-keyset-aead`, and that it retires
`market_config.secret_at_rest`, whose placement in configuration the same reasoning as D29's
rejects. This change amends that helper's docstring, which today calls it the one place such
encryption lives, to say the keyed component supersedes it and why it remains.

Rejected:

- An unowned row in the change index, which would duplicate the gap `harden-shared-relays`
  already owns.
- Leaving the docstring as it is, which would keep stating something false.

### D31 — The buyer's introduction client leaves the core layer, and buyers install no storefront half

The buyer's introduction client was `core_buyer.introductions.IntroductionTransport`, in the
core layer, whose scope is empty, although introductions are the `contact-exchange.v1`
mechanism's (finding `52 O1` of the second implementation round). It repeated the routes and
operation names `kit/contact-exchange` owns, which core may not import, so the route contract
had two owners and `make check-architecture`, reading imports, could not see it; and since
contact exchange depends on custody, every buyer mounting its commands installed custody,
`arkhai-keyset-aead`, SQLAlchemy and Tink, which D29 counted against itself.

`core_buyer.introductions` is deleted. Contact exchange owns every client of its routes — the
buyer's, the seller's and the operator's — as typed methods over the storefront client's
`authenticated_request` (D36), and buyers install neither the storefront's half of the
mechanism nor custody's store or Tink (D32, D33). What a buyer needs is not a "buyer half":
the VM buyer composes the mechanism's registration, shared by both roles, so the cut is
between the mechanism's shared half — its registration, route contract and wire models,
clients and buyer commands — and the storefront's runtime. The buyers, the storefronts' tests
and the end-to-end scenarios use the clients, and the exact-retry tests pass their request id
through them (`50 F3`).

The move takes the introductions row of `buyers-use-the-storefront-client`, which keeps its
other callers and shrinks to them, and settles the introductions bullet of
`kit-owned-storefront-shell`'s client-placement question.

Rejected:

- Leaving the move to `buyers-use-the-storefront-client`, while this change extended the core
  transport; the dependency is removed while the change is in it.
- Kit client methods over the storefront client without separating the storefront's runtime,
  which removes the core dependency but leaves custody and Tink in every buyer.
- Moving `IntroductionTransport` into the kit as it is, the kit depending on `core_buyer`: it
  moves the hand-built signing path rather than removing it and pulls the buyer runtime into
  every storefront.

### D32 — A light mechanism kit and its storefront runtime, a mechanism listing its kits

Contact exchange is two distributions:

```text
kit/contact-exchange             arkhai-kit-contact-exchange 0.6.0            market_contact_exchange
  the registration, the route contract and wire models (routes.py), the buyer's, seller's
  and operator's client pairs, the buyer commands
kit/contact-exchange-storefront  arkhai-kit-contact-exchange-storefront 0.1.0  market_contact_exchange_storefront
  the route service, the custody adapter, the migrations, the loops, the dispatch claims,
  retention and the composition
```

Buyers depend on the light kit alone; the storefronts depend on both. The light kit depends
on `arkhai-core`, custody's contracts (D33), the settlement runtime, the storefront client
(D34), pydantic and typer; the storefront kit on `arkhai-core`, whose settlement types its
composition imports, the light kit, custody, the migration engine, the identity kit, the
settlement runtime, the time component and SQLAlchemy. The storefront kit
depends on the light kit and never the reverse, held by acyclicity and by a boundary test in
the light kit forbidding the import, as `kit/site` and `kit/resource-pools` hold theirs.

Both know `contact-exchange.v1`, so the mechanism-scope rule admits more than one kit: a
mechanism's row in `ARCHITECTURE.toml` lists its kits, and only those hold its scope.

```toml
[[mechanisms]]
name = "contact-exchange"
kits = ["arkhai-kit-contact-exchange", "arkhai-kit-contact-exchange-storefront"]
tokens = ["contact-exchange.v1"]
```

`package-layers.md`'s kit row and `ARCHITECTURE.md`, "Kit areas", say a mechanism's scope is
held only by the kits its row lists, and `scripts/architecture.py` reads the list; Alkahest
and Arkhai payments list one kit each and change nothing. A caller of the mechanism's routes
installs none of the storefront's service code, the reason `implementation.md`, "Route
contracts and their HTTP binding", gives for a thin client package, and the boundary is
one distributions and `make check-architecture` hold.

Rejected:

- One distribution with a `storefront` extra and subpackage, after `kit/schema-migrations`'
  and `kit/delivery`'s extras. It needs no rule change, and the client sits "beside the
  capability" as that section allows, but buyers install the storefront's service code,
  unimportable without its extra, and only an import test holds the boundary.
- `kit/deal-lifecycle`'s pattern of contracts, client, buyer and runtime packages. On top of
  the rule change it widens the `contracts` kind allowlist for custody's validator and needs a
  library package for the registration, which uses the settlement runtime: four packages for
  the boundary two give.
- A `kit/contact-exchange-client` of empty scope, which passes the check by never naming the
  mechanism's token while knowing its routes: the knowledge the check cannot see that this
  change removes from `core_buyer`.
- The storefront runtime as a compute-family specialization, `domains/compute/contact-exchange`,
  which the scope rule admits without change; the runtime knows nothing of compute, and API
  credits, which has no family, could never compose it.

### D33 — Custody's contracts package

Custody is two distributions: `kit/introduction-custody-contracts`
(`arkhai-kit-introduction-custody-contracts` 0.1.0, imported as
`market_introduction_custody_contracts`), a contracts package of empty scope depending on the
standard library alone, holds the payload validator and its bounds, the role and context
bounds, the disclosure value, `INDEFINITE_RETENTION` and the deleted outcome's code;
`kit/introduction-custody` holds the store, schema, key checks and workers and depends on its
contracts. The contact-exchange light kit and, with `add-buyer-compute-rfqs`, the RFQ buyer
depend on the contracts alone; the storefront kit and the registry on custody. Custody's
scope is empty, so no rule changes, and the `contracts` kind allowlist holds the package's
lightness.

Rejected:

- A light base and a `store` extra in one distribution. Buyers would install custody's store
  code, the reason D32 rejects the same shape for contact exchange.
- The validator in contact exchange, custody taking the bounds as a parameter. The registry
  would need a second validator (D8, D24).
- Custody unchanged, which installs Tink in every buyer through the registration.

### D34 — A refused signed response carries its body

`StorefrontClientError` gains `body`, the verified JSON of a refused signed response, so a
typed method over `authenticated_request` reads its detail; `arkhai-core-storefront-client`
takes its one version bump. The light kit declares the storefront client, a client kit of
empty scope, and its buyer and seller clients raise the kit's
`IntroductionPayloadsDeleted(obligation_ref, payloads_deleted_at)` for the deleted outcome,
any other refusal staying a `StorefrontClientError` with its body.

Rejected:

- Detecting the error by its attributes without declaring the client: it catches broadly and
  hides the edge from the check.
- Parsing the error's text, which holds 200 characters of the body.
- The kit's own HTTP calls for these routes, a second signed transport.

### D35 — Trust is resolved per command

Each introduction command constructs its storefront client from a fresh resolution of the
seller's publisher set, `expected_publishers=resolve()`, the domain buyer's resolver recording
`publisher_trust_refreshed` as before. Each command makes one request, so this is the
per-request resolution the core transport made.

Rejected: a resolver in the storefront client, `buyers-use-the-storefront-client`'s open
question for every route family, which keeps it.

### D36 — The clients and what a domain buyer supplies

The light kit's clients come as async and sync pairs with identical signatures and a
`request_id` keyword, after its seller and operator clients and `kit/pool-overrides`':

```python
class SyncIntroductionBuyerClient:               # and IntroductionBuyerClient, async
    def start_introduction(self, obligation_ref: str, *, negotiation_id: str,
                           contact_payload: Mapping[str, str],
                           request_id: str | None = None) -> IntroductionReveal: ...
    def read_introduction(self, obligation_ref: str, *,
                          request_id: str | None = None) -> IntroductionReveal: ...
    def end_introduction(self, obligation_ref: str, *, negotiation_id: str,
                         request_id: str | None = None) -> IntroductionDeletedOutcome: ...

@dataclass(frozen=True)
class RecoveredIntroductionRun:
    negotiation_id: str
    settlement_plan: Mapping[str, Any] | None
    client: SyncIntroductionBuyerClient
    record: Callable[..., None]
    deliver: Callable[[Mapping[str, Any]], None] | None = None
```

`start_introduction` and `read_introduction` raise `IntroductionPayloadsDeleted`;
`end_introduction` answers the deleted outcome as its result. `IntroductionCommandContext`
loses `deleted_error`, the commands catching the kit's own error. A domain buyer builds the
storefront client as D35 says and wraps it, and gains `arkhai-core-storefront-client`. A
repeated `request_id` on one instance, with its content unchanged, is an exact retry under the
replay contract: the storefront client refuses changed content and signs the request again,
and the replay hash excludes freshness and the lookup key, so an exact-retry test is exact
without byte-identical requests.

Rejected: the three callables a domain buyer wires to its transport, a seam whose only job is
choosing the transport the kit now owns.

### D37 — Module placement, versions and the release record

- The light kit: `settlement_config.py`, `client.py`, `routes.py` — the route and operation
  constants, the request and response models the routes bind, from `seller_client.py`
  and `introduction_routes.py`, and the obligation-reference type (D39) — `buyer_client.py`, `seller_client.py`, `admin_client.py`,
  `buyer_commands.py`.
- The storefront kit: `composition.py`, the route service,
  `custody_store.py`, `custody_loops.py`, `migrations.py`, `retention.py`, `store.py`.
- Custody's contracts: `validation.py`, the record and error types the contracts name, and the
  retention constants and disclosure value from `retention.py`, whose sweep stays in custody.
- `core_buyer.introductions`, its test and its export are removed.
- Versions: `arkhai-core-buyer` 0.9.0, `arkhai-kit-contact-exchange` 0.6.0 and both buyers
  were bumped once in this change already; custody 0.1.0 is unreleased; the two new packages
  start at 0.1.0; `arkhai-core-storefront-client` takes one bump.
- `manifests/release-components.json` gains the two new units; `published-packages.md` gains
  their rows, and the buyer rows gain `arkhai-core-storefront-client`; `ARCHITECTURE.toml`'s
  mechanism rows take `kits`, and no override or exception row is added.
- `core_buyer.delivery` stays: it is mechanism-neutral through `kit/delivery`.

### D38 — The third round's cadence

One round, in four sessions, then one implementation review and validation of it:

1. Custody's contracts package (D33) and `StorefrontClientError.body` (D34).
2. The mechanism's `kits` rule (D32) and the light contact-exchange kit with its clients
   (D34, D36, D37, D39).
3. `kit/contact-exchange-storefront`, both storefronts composed from it.
4. Both buyers onto the clients (D35), `core_buyer.introductions` deleted, the storefronts'
   tests and the end-to-end scenarios onto the clients, the exact-retry tests passing their
   request id (`50 F3`), and the release record.

Each session leaves a working tree, and each is sized to finish without compacting.

### D39 — The typed clients validate by the shared contract before sending

Each of the light kit's clients builds the request model its route binds before sending —
`IntroductionStart` for a start, with custody's payload validator through its field
validator; `IntroductionEnd` for an end; the obligation reference for a read, an end's path or
an operator's deletion — and a refusal raises the model's `ValidationError` before anything is
signed. The
buyer's `introduce` reports it as a usage error on `--contact`; `parse_contact` keeps only the
`key=value` parsing. The storefront binds the same models and refuses on its own, whatever
sent the request.

The obligation reference is one constrained type in the light kit's `routes.py`, 64 lowercase
hexadecimal characters (`69 F2`): `IntroductionStart.obligation_ref` uses it, both storefronts
bind it at the read, end and operator-delete path parameters, and every client validates a
reference through it before signing or formatting it into a path. A malformed reference is
something the request establishes by itself, so the client refuses it and the storefront
answers 422 before any lookup; a well-formed reference naming no introduction keeps the
absent-record outcome.

This is the engineering guidance applied: `implementation.md`, "Route contracts and their HTTP
binding" — "a typed caller and the server refuse it before dispatch" — and "Deciding which
party is authoritative" — a party "cannot rely on the counterparty running a particular
client". The storefront's own refusal is proven by a rejection-path test,
`integration-tests.md`'s first exception, sending the body through the storefront client's
`authenticated_request`. A buyer older than a storefront that loosens a bound refuses what that
storefront would accept until it upgrades; D24 keeps the bounds a release shipped.

Rejected:

- The check in the command alone, the client a plain transport: it contradicts the guidance
  above, and every other caller of the client sends unchecked.
- No buyer-side check, the buyer signing and sending an over-bound payload to read the
  storefront's refusal.

## Open Questions

What `add-buyer-compute-rfqs` implements for the registry is decided here (D11, D16, D17,
D18, D19, D23, D26).

## Verification

Unit tests in `tools/keyset-aead` prove encryption and decryption with associated data, a
refused moved or forged ciphertext, key ids read from prefixes, the keyset refusals, verified
re-encryption, and that no error carries key material; its structure test holds its boundary.
Integration tests in `kit/introduction-custody` prove, on SQLite: encryption and the
associated-data binding, a slot swap failing under repeated role labels among it,
re-encryption with plaintext equality and per-key counts, the startup refusals, one-way
redaction under the trigger and under concurrent reads, reveal idempotency, read's three
results, window changes, early end, held contacts with their repeated, conflicting and
absent holds and promotions — a repeat promotion converging only on the introduction its
own held contact created, redacted or not — the promotion source unchangeable under the
trigger, restore redaction, and the workers' pause, preview and step.
Each storefront's integration tests prove its composition through its own routes: the
keyset refusals, the startup sweep, early end and its refusal for an unrevealed
introduction, exact retries after a redaction, an exact retry completing a
failed start with one seller dispatch, and the migration-command mode. The
storefront migration-chain tests prove the D15 migration from 0.3.0 and 0.4.0
databases. The contact-exchange lane scenarios keep passing, with early end added.
Unit tests in `kit/introduction-custody-contracts` prove the validator's bounds and the role
and context bounds. Unit tests in the light contact-exchange kit prove each client pair's
parity, its request built from the shared model and refused before sending, a malformed
obligation reference refused before signing, the deleted
outcome raised from a refused response's body, and a boundary test that the kit imports no
storefront kit, custody store, SQLAlchemy or Tink; `core/storefront-client`'s tests prove a
refused signed response's body on the error. The architecture check's tests prove a mechanism
row listing two kits, each holding the scope and no other kit. Each storefront's integration
tests reach the introduction routes through the clients, with rejection-path tests of an
over-bound start body and of a malformed obligation reference on the read, end and
operator-delete paths, answered 422, and the exact-retry tests pass their request id through them; both
buyers' tests drive the introduction commands over the clients.

## Where the code refines the design's text

Closeout read the promoted documents against the code, which pre-closeout reviews 84 and 91
read, and the documents describe the code. Where this design's text is looser than the code,
the code's behaviour is within every requirement of the change's deltas:

- D12, D29: the keyset policy refuses every output prefix but Tink's own (`RAW`, `LEGACY`
  and `CRUNCHY`), 128-bit AES-GCM keys, an empty keyset and invalid key material, and
  judges every key holding material whatever its status; `ReencryptionError` is a third
  published error.
- D33: the contracts package holds the disclosure's literals and `canonical_json`;
  `retention_disclosure` itself is `market_introduction_custody.retention`'s.
- D20: the dispatch claim is `kit/contact-exchange-storefront`'s, after D32's split.
- D14, D17: the storefront loops are registered as `introduction_retention` and
  `introduction_rekey`, stepped through the routes `introduction-retention` and
  `introduction-rekey`; the loop controller owns their timers, gates and locks, and builds
  a worker per step.
- D14: a key holding nothing is absent from the status's `keys` rather than listed at zero,
  as the rotation requirement's scenario allows.
- D22: the storefront's status carries the window and `oldest_overdue_seconds`; the last
  cycle's count is in the `run-cycle` answer, the `[RETENTION]` log line and the
  `lifecycle` status.
- D18: restore redaction runs only on a database at the image's migrations, so the
  handbook's procedure migrates a database `--check` reports behind before redacting; the
  bare-metal command reads only `db_path` and logs at INFO.
- D19: bare metal opens custody, and needs a keyset, whenever a `[Settlement.contact]`
  section is configured, even disabled; VM only while contact exchange is enabled.
- D13, D24: `promote` validates the other party's contact, the roles and the context;
  `hold` validates its role and contact.
- D15: the migration runs with `secure_delete` on and compacts the database afterwards
  (`DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup").

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1–D8, D13, D14, D16, D18, D21–D24 | `openspec/specs/introduction-custody/spec.md` |
| D1, D10–D14, D16, D17, D20, D21 | `openspec/specs/introduction-custody/architecture.md`, created at closeout ("One layer for every host", "Two packages", "The schema and the store", "Keyed encryption through Tink", "The record and what its ciphertexts are bound to", "Rotation re-encrypts", "Held contacts", "The workers", "What custody does not hold") |
| D19 | `openspec/specs/introduction-custody/configuration.md`, created at closeout; `openspec/specs/contact-exchange-settlement/configuration.md`, "Contact-exchange custody"; `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Kubernetes: ConfigMap and Secret mounting" (its pass-through configuration), "Per-domain stack composition" and "Release topology" |
| D10, D15, D27, D28 | `openspec/specs/contact-exchange-settlement/spec.md` |
| D9, D28 | `openspec/specs/introduction-delivery/spec.md` |
| D10 | `openspec/specs/README.md`, rows for `introduction-custody` and `keyset-aead`; `docs/development/ARCHITECTURE.md`, "Kit areas"; `docs/guidance/repository/published-packages.md`, its table of packages |
| D12 | `docs/guidance/repository/production-code.md`, "Libraries"; `openspec/specs/introduction-custody/architecture.md`, "Keyed encryption through Tink" |
| D14 | `docs/guidance/engineering/persistence.md`, "An integrity guarantee over encrypted data is stated over its decrypted value", with an example |
| D6, D7, D14, D15, D18, D22 | `docs/operator-handbook.md`, "Introduction custody on a storefront" (status, the retention sweep, ending one introduction, rotating the keyset, redacting a restored backup) and "Upgrading a deployment", "What the upgrade from v0.3.0 changes" |
| D15, D18 | `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup" |
| D17 | `docs/development/ARCHITECTURE.md`, "Operator lifecycle controls"; `openspec/specs/introduction-custody/architecture.md`, "The workers" |
| D20; D9, D28 | `openspec/specs/introduction-delivery/architecture.md`: the dispatch claim beside custody (D20); "Completing an interrupted reveal is the buyer's", an exact retry of a failed start completing it (D9, D28) |
| D26 | `docs/development/ROADMAP.md`, "Goal 9 — Let buyers request compute and be introduced to sellers who can supply it": its current state names introduction custody as delivered for the storefronts, its gap row for this change is removed, and `add-buyer-compute-rfqs`' gap names the registry's composition of custody |
| D36 | `docs/development/ROADMAP.md`, "Goal 4 — Make a domain a composition of kit": its gap of typed clients taking no request ID no longer names the buyer's introduction client |
| Campaign index currency (D16, D26, D30, D31) | `openspec/changes/README.md`: this change's row `in closeout` with its delivered outcome; `add-buyer-compute-rfqs`' row naming the registry's composition (D26) and, added at closeout, custody's held-contact interface (D16); `harden-shared-relays`' row naming `arkhai-keyset-aead` and the retirement of `market_config.secret_at_rest` (D30); `buyers-use-the-storefront-client`'s row and design naming no introduction caller as its own and `kit-owned-storefront-shell`'s placement question settling the introductions (D31), confirmed; the campaign graph unchanged |
| D28's grounds | `docs/development/ARCHITECTURE.md`'s admission core and `docs/guidance/engineering/implementation.md`'s exact retry, as written, which gain nothing |
| D29 | `openspec/specs/keyset-aead/spec.md`, written by the archive, and `openspec/specs/keyset-aead/architecture.md`, created at closeout; `openspec/specs/README.md`; `tools/README.md`, "Standalone infrastructure components", its `keyset-aead/` subsection; `docs/guidance/repository/package-layers.md`, its standalone components; `docs/guidance/repository/published-packages.md`; `docs/operator-handbook.md`, "Rotating the keyset" |
| D30 | `openspec/changes/README.md`, `harden-shared-relays`' row; `kit/config/src/market_config/secret_at_rest.py`'s docstring |
| D31, D36 | `openspec/specs/contact-exchange-settlement/spec.md`, the mechanism's buyer commands over its typed clients |
| D32 | `docs/guidance/repository/package-layers.md`, "Scope"; `docs/development/ARCHITECTURE.toml`'s mechanism rows; `docs/development/ARCHITECTURE.md`, "Kit areas"; `docs/guidance/repository/published-packages.md` |
| D33 | `openspec/specs/introduction-custody/architecture.md`, "Two packages"; `docs/development/ARCHITECTURE.md`, "Kit areas"; `docs/guidance/repository/published-packages.md` |
| D34 | `core/storefront-client/README.md`, "Authentication guarantees" |
| D35, D37, D38 | no permanent destination: D35 restates the per-request resolution the commands keep, D37 is placement the code and the release record carry, and D38 is change history |
| D39 | `openspec/specs/contact-exchange-settlement/spec.md`; its grounds are `docs/guidance/engineering/implementation.md` and `integration-tests.md` as written, which gain nothing |
