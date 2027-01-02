# Design: own-settlement-evidence-in-kit

## Context

**One database per storefront, one chain per composition.** Each storefront owns one
SQLite database (`docs/guidance/repository/service-databases.md`, "Each service owns
its database"). Its migration chain composes core storefront's baseline, the baseline
of each kit it composes that owns tables, and its domain's baseline, then the
migrations after them, in a declared order (`deployment-state`'s "Composition-owned
migration ordering"). Every baseline reproduces what marketplace 0.3.0 built and is
never edited (`deployment-state`'s "A chain begins at its supported baseline"); every
chain's floor is marketplace 0.3.0. A kit contributes the same migrations to every
chain that composes it, and a later migration a kit declares is listed by each chain
under one identifier: `contact_exchange_introductions_into_custody` and the admission
core's replay table are two. Each storefront's client subclasses core's `SQLiteClient`
over that one database
(`core/storefront/src/core_storefront/sqlite_client.py`).

**What each storefront persists.**

| Storefront | Client | Chain | Tables its baseline creates | Where it reaches into shared tables |
|---|---|---|---|---|
| Core | `core_storefront/sqlite_client.py` (4,091 lines) | `core_storefront/migrations.py` (693) | `negotiation_threads`, `negotiation_local_state`, `negotiation_messages`, `listings`, `capacity_holds`, `storefront_listing_bindings`, `storefront_domain_artifacts`, `credentials`, `stage_events`, `escrows`, `deal_heartbeats`, `auth_replay_reservations`, `service_peers`, `identity_subjects`, `identity_bindings`, `identity_rotations`, `identity_claims`, `identity_audit`, `publications` | — |
| VM | `market_storefront/utils/sqlite_client.py` (167) and `payment_repository.py` (593) | `utils/migrations.py` | `vm_settlement_evidence`, `vm_delivery_records` | Its baseline adds `obligation_ref` and `obligation_index` to `escrows` with two indexes; `bind_escrow_obligation` writes them; `_ESCROW_COLS` is widened; `list_listing_source_envelopes` reads `storefront_listing_bindings`; its unsettled scan joins `negotiation_threads` |
| API credits | `apicredits_storefront/utils/sqlite_client.py` (215) and `settlement_repository.py` (228) | `utils/migrations.py` | `credit_deal_terms`, `api_credit_settlement_evidence`, `api_credit_issuance_progress`, `api_credit_issuance_evidence`, `api_credit_private_results` | The same two columns on `escrows` under differently named indexes; the same `bind_escrow_obligation`; `_ESCROW_COLS` widened; `refuse_unbound_listings` joins `listings` and `storefront_listing_bindings`; its unsettled scan joins `negotiation_threads` |
| Bare metal | `arkhai_bare_metal_storefront/sqlite_client.py` (1,075) | `migrations.py` | `bare_metal_selected_site_bindings`, `bare_metal_fulfillment_lifecycle`, `bare_metal_settlement_records`, `bare_metal_opening_listings` | Joins on `negotiation_threads`, `storefront_listing_bindings` and `listings`; writes `escrows` rows through core's accessors; no obligation columns |

**Three settlement-evidence stores of one shape.**

| | `vm_settlement_evidence` | `api_credit_settlement_evidence` | `bare_metal_settlement_records` |
|---|---|---|---|
| Key | `negotiation_id` | `negotiation_id` | `negotiation_id` |
| Mechanism | `mechanism` | `mechanism` | `mechanism` |
| Agreement digest | `agreement_sha256` | `agreement_digest` | `agreement_sha256` |
| Reference | `settlement_ref`, unique | `settlement_ref`, unique | `settlement_ref`, unique |
| Status | `pending`, `verified`, `refunding`, `refunded` | `pending`, `verified`, `failed`, `refunding`, `refunded` | `accepted`, `settlement_verified`, `failed`, `refunding`, `refunded` |
| Payload | `evidence_json` | `evidence` | `evidence_json`, checked `json_valid` |
| Timestamps | none | none | `created_at`, `updated_at` |

All three digests are the SHA-256 of the accepted Agreement's bytes. Each store takes
and returns core's `SettlementEvidence`
(`core/src/market_core/settlement.py`), whose docstring leaves status and payload to
the domain, and each payload is a versioned document of its domain:
`vm.settlement-evidence.v1`, which carries the `vm.delivery-facts` document,
`api_credits.settlement-evidence.v1`, and bare metal's `EvidencePayload`.

Each store has the same operations. The VM's are on `VmSettlementRepository`
(`payment_repository.py`), API credits' on `SettlementRepository`
(`settlement_repository.py`), bare metal's on its client:

| Operation | VM | API credits | Bare metal |
|---|---|---|---|
| First row | When a stage first saves evidence | When a stage first saves evidence | At acceptance, as `accepted` (`record_bare_metal_settlement_acceptance`) |
| Save | Refuses a changed mechanism, digest or established reference; verified evidence is immutable | The same; its check that a later write keeps the accepted delivery inputs is unreachable, after a `raise` | The same, and it confirms the deal's commitment in the same transaction |
| Refund intent | From `verified` only; any other state raises | From `verified` only | From any status but `refunded`, an unverified `accepted` record included |
| Abandon intent | Back to `verified` | Back to `verified`, when that was the prior status | Back to whatever prior status the caller passes |
| Refunded | From `refunding` | From `refunding` | From `accepted`, `settlement_verified` or `refunding`, setting the reference |
| Unsettled scan | Threads of a mechanism with no evidence, or `pending` or `verified` evidence and no delivery record, or `refunding` | No evidence, `pending`, `refunding`, or `verified` with issuance absent or still provisioning | `accepted`, `refunding`, or `settlement_verified` with no lifecycle row |

Three properties hold in every copy and are what a shared store must keep. A refund
and the start of delivery are decided by one serialized write each over the evidence
row and the domain's own progress table, so exactly one wins
(`record_vm_refund_intent` and `insert_vm_delivery`; `record_refund_intent` and
`claim_delivery_start`; `record_bare_metal_refund_intent` and the lifecycle row's
creation). The unsettled scan filters before its limit, so completed deals never crowd
out an open one, and its filter reads the domain's progress table. And
`vm_delivery_records.negotiation_id` is a foreign key to `vm_settlement_evidence`.

`kit/settlement-runtime` already resolves a settlement over these stores without
knowing them: `SettlementLookup` (`admin_routes.py`) takes each storefront's lookup by
reference and by negotiation and tries them in that order. The kit owns the obligation
journal's two tables and declares their baseline in every chain
(`market_settlement_runtime/migrations.py`).

The permanent specifications state the three stores as each domain's:
`vm-storefront-fulfillment`'s "VM evidence and delivery progress are not payment
escrows", `api-credits`' "API-credit settlement evidence has independent persistence"
and `physical-provisioning`'s "Bare-metal evidence is independent of escrow rows".
`market-composition`'s "Core evidence shape and domain payload ownership" makes the
status domain-defined and forbids core from prescribing its transitions. The three
domain requirements each say an incompatible evidence schema requires an explicit
database reset, which the repository's versioning rule contradicts: state rolls
forward, and nothing is deleted or started fresh
(`docs/guidance/repository/package-versions.md`, "Before 1.0.0").

**Two domains alter core's `escrows`.** The VM baseline runs `ALTER TABLE escrows ADD
COLUMN obligation_ref TEXT` and `obligation_index INTEGER` and creates
`idx_escrows_obligation_ref` and `idx_escrows_negotiation_obligation`. The API-credit
baseline adds the same columns and creates `idx_credit_escrows_obligation_ref` and
`idx_credit_escrows_negotiation_obligation`. Each storefront's client carries
`bind_escrow_obligation`, the same body, called once by each
(`market_storefront/settlement_composition.py`;
`apicredits_storefront/domain_runtime.py`). Bare metal inserts and loads escrow rows
through core's client (`arkhai_bare_metal_storefront/settlement_stages.py`), whose
reads name the columns in `_ESCROW_COLS`, and its database has neither obligation
column. The kit's obligation journal already ties an obligation to its escrow:
`settlement_obligations` holds `obligation_ref`, `obligation_index` and
`mechanism_ref`, and core's client joins the two tables on `mechanism_ref`, the
escrow's uid (`list_escrows_missing_obligation_records`).

**The thread binding.** `negotiation_threads` has six nullable binding columns that a
trigger requires to be all set or all null. `copy_listing_binding_to_thread` fills
them once from `storefront_listing_bindings`, and the VM and bare-metal adapters call
it from their `persist_opening` hook. The API-credit adapter's `_persist_opening`
saves the credit terms and does not, so every API-credit thread has six nulls. Every
API-credit listing has a binding: the storefront refuses a database holding one
without (`refuse_unbound_listings`), as marketplace 0.3.0 did. Nothing reads an
API-credit thread's binding today.

**Authentication.** Every storefront admits its requests through one admission core,
`kit/authenticated-requests`, under protocol version 3. The storefront role's layer is
one module, `core/storefront/src/core_storefront/admission.py`: the role names, the
verified-principal trust, the signed-outcome captures, the shared unauthenticated
paths and `storefront_admission_core`. `kit/storefront` takes the core with the
operations in `StorefrontOperations` and installs it
(`kit/storefront/src/market_storefront_kit/composition.py`). Each storefront keeps a
module of trust wiring (`admission.py`: 255 lines in the VM storefront, 172 in bare
metal's, 192 in API credits'), which `marketplace-identity`'s companion states as
intended: "Each keeps its own wiring: which roles and principals each route admits,
and where its trust comes from". The API-credit storefront declares its listing pause,
resume and negotiation advance for the operation and resource the typed client signs.
No storefront holds request or authentication middleware.

**The role's composition.** `core/storefront` is the storefront role's composition.
Two kits and both compute vocabulary packages import it under four layer exceptions in
`docs/development/ARCHITECTURE.toml`, which `kit-owned-storefront-shell` owns and
removes by carving the contracts they import out of it. That carve-out leaves the
role's persistence, migrations and identity authority in `core/storefront`, which a
kit may not import.

**Unification.** `unify-vm-and-bare-metal-storefronts` leaves one compute storefront
program and deletes bare metal's routes, runtime and server; bare metal's contract,
hooks, codecs and tables remain as its contribution (its D10, D11). Its persistence
question recommends one fixed chain for the compute storefront, holding both domains'
baselines, so a compute database holds `vm_settlement_evidence` and
`bare_metal_settlement_records` side by side, and a released bare-metal database runs
the VM baseline when it upgrades. API credits keeps a storefront and a database of its
own.

**Released.** `marketplace-v0.4.0` is the newest release tag and `marketplace-v0.3.0`
the one before, read with `git log --tags --no-walk --decorate` after fetching on
2026-12-11. Both carry the three evidence tables in the shape above, the obligation
columns on the VM and API-credit `escrows` under their two pairs of index names, and
API-credit threads with no binding. The floor fixture each storefront commits
(`tests/fixtures/v0_3_0_floor/ddl.sql`) shows the same.

## Decisions

### D1 — The change is the storefronts' settlement persistence, and it is Goal 4's

The change removes the settlement state each domain keeps beside the kit that runs
settlement: the three evidence stores (D2), the obligation columns two domains add to a
shared table (D3), and the binding one adapter omits (D4). It states the rule those
three are instances of: which package declares a table every storefront holds, and
what a domain's chain and client may do to one. The rule's wording is Q3, and D2 to D4
hold under each of its alternatives.

A domain's own state stays the domain's: its evidence payload, its delivery or
issuance progress, its selected-site bindings and private results.

It is Goal 4's work. A domain-local copy of state the kit's runtime already reads is
what the goal's completion test forbids, "no domain-local copy of an extracted
concern", and each of the three is such a copy.

The change is named `own-settlement-evidence-in-kit` for the largest of the three.

Rejected:

- Stating the rule and moving only the obligation columns and their accessor, leaving
  each domain's tables alone. It is about sixty duplicated lines and a sentence, and it
  leaves the largest copy, the evidence stores, as a gap no change owns.
- Folding the persistence work into another open change and archiving this one. No
  open change works on these tables, and the evidence store needs a design of its own.

### D2 — One kit-owned store holds every storefront's settlement evidence

One store, owned by a kit, holds the settlement evidence of every deal a storefront
accepts, whatever its domain or mechanism: one table, one status vocabulary, one
repository with the save, the two lookups, the refund transitions and the unsettled
scan. `vm_settlement_evidence`, `api_credit_settlement_evidence` and
`bare_metal_settlement_records` are retired with their repositories, and every row
they hold is carried (D8). The kit resolves a settlement reference from its own store,
so a storefront injects no lookup.

The payload stays the domain's. The store keeps it as the domain wrote it, checks only
the identity around it — negotiation, mechanism, Agreement digest, established
reference — and interprets none of it.

The store keeps the three properties every copy has: a refund and the start of
delivery are decided by one serialized write each; the unsettled scan filters before
its limit; and verified evidence is never replaced.

One store is one mechanism for one concern. The three copies differ where nobody
decided they should: whether an unverified deal can acquire refund intent, which
statuses a refund completes from, and a check one copy never runs. A defect fixed in
one stays live in the others.

The home, the columns, the vocabulary and how a domain's progress table takes part in
the serialized writes are Q1.

Rejected:

- One kit repository class over three domain tables, the table's name a parameter.
  The code would be shared and the schema would not: three tables, three vocabularies,
  and a kit that names a domain's table.
- Keeping the tables as they are, which the change's earlier scope did ("tables
  stay"). It leaves the copies.
- Holding evidence on `escrows` or `negotiation_threads`. Evidence is not an escrow:
  a payments deal has evidence and no escrow, as the three domain requirements say.

### D3 — The obligation columns and their accessor are declared once

The binding of an escrow to the obligation it accepted — `obligation_ref` and
`obligation_index` on `escrows`, written by `bind_escrow_obligation` — belongs to the
shared chain and the shared client, not to a domain. One accessor writes it, the VM
and API-credit clients lose their copies and their widened column lists, and neither
domain's chain is where a later change to it is declared. Every database that holds
the columns holds them under one pair of index names.

A baseline is never edited, so the VM and API-credit baselines keep the statements
that add the columns for as long as marketplace 0.3.0 is the floor. How the shared
migrations take the columns over, what a bare-metal database gains, and how that
meets a bare-metal database later running the VM baseline, is Q3.

Rejected: leaving the columns each domain's. Two packages would go on altering a table
neither owns, and the next domain to settle an obligation would add them a third time.

### D4 — The API-credit storefront records a thread's binding when it accepts an opening

An API-credit negotiation thread carries its listing's durable binding — listing,
origin site, offering mode, domain identity and contract version — from the moment its
opening is accepted, as a VM and a bare-metal thread do. `storefront-publication`'s
scenario "An unbacked listing enters a negotiation" then holds for every storefront.

Whether the copy stays a call in each adapter's hook or moves to where no adapter can
omit it, and what becomes of threads a released database already holds, is Q5.

Rejected: leaving it until something reads an API-credit thread's binding. The
scenario is normative for every storefront, and core's client resolves a record's
contract from its thread's binding wherever it checks a fulfillment context
(`validate_fulfillment_context_binding`), so the first shared reader would meet a
thread it cannot resolve.

### D5 — Request authentication is not this change's

Every storefront admits through one admission core. `kit/authenticated-requests` holds
the core, `core_storefront.admission` the storefront role's layer in one copy, and
`kit/storefront` installs it; `marketplace-identity` specifies it. This change adds
and moves nothing there.

What still differs between storefronts has an owner nearer to it:

- How a route is declared — inline in the VM storefront, an operation table in API
  credits', a route table in bare metal's — follows the route set, which is
  `kit-owned-storefront-shell`'s.
- The administrator's negotiation list parses its buyer filter in three copies of one
  body, one in each storefront's route: the scheme and the identifier are supplied
  together or the request is refused
  (`market_storefront/controllers/negotiations_controller.py`,
  `apicredits_storefront/controllers/negotiations_controller.py`,
  `arkhai_bare_metal_storefront/api.py`). It is route code and goes when the route is
  bound once, which is `kit-owned-storefront-shell`'s.
- Each storefront's trust wiring stands, as `marketplace-identity`'s companion says.
- The API-credit storefront's administrators are a static configured set under
  `[identity.admin_principals].identities` with no rotation route, where the VM
  storefront's are durable identity subjects from
  `[identity.administrators.<subject>].principals` with rotation, status and
  retirement routes. That is an identity-lifecycle matter, noted on
  `complete-service-identity-lifecycle`.

Rejected: keeping an authentication remainder here. Each piece would be the only one
of its kind in a persistence change, and each has a change whose subject it is.

### D6 — The `core/storefront` contracts carve-out is `kit-owned-storefront-shell`'s

Carving what the kits and the compute vocabulary packages import out of
`core/storefront`, and the four layer exception rows in
`docs/development/ARCHITECTURE.toml`, are `kit-owned-storefront-shell`'s. This change
owns no exception row and creates no package for it.

Rejected: keeping the carve-out as this change's first step. It concerns neither
settlement nor persistence, and the shell is its first consumer.

### D7 — Bare metal's tables are in scope, and its storefront program is not

`bare_metal_settlement_records` is one of the three stores D2 replaces, and bare
metal's joins on shared tables fall under the rule of D1. Both belong to the
bare-metal contribution, which remains after
`unify-vm-and-bare-metal-storefronts`.

Nothing is built for the dedicated bare-metal storefront program. Its routes, runtime,
server and admission module are deleted by that change, and this change reconciles
none of them. Where bare metal's store is reached from that program's modules, this
change repoints the call and moves nothing else.

Rejected: leaving bare metal's store until unification lands. Its table is a third of
the duplication, it survives unification unchanged, and the migration that carries its
rows is the same in a bare-metal chain and in the compute chain (Q6).

### D8 — Every released storefront database rolls forward

Compatibility is owed to `marketplace-v0.4.0`, the newest release tag, and to
`marketplace-v0.3.0`, the floor every storefront chain adopts.

- Every evidence row either release wrote is carried into the store, with its payload
  column as stored. `vm.settlement-evidence.v1`, `vm.delivery-facts` version 1 and
  `api_credits.settlement-evidence.v1` are retained records and stay readable
  (`docs/guidance/engineering/persistence.md`, "A retained record stays readable").
- The work is done by migrations appended after the baselines. No baseline is edited,
  and the floor does not move.
- The cutover is atomic for a database: it validates every row before it writes, and a
  row it cannot carry rolls the whole conversion back and is named in the refusal
  (`docs/guidance/engineering/persistence.md`, "Atomic cutovers of live records").
- No database is reset, discarded or started fresh. The sentence in the three domain
  requirements that an incompatible evidence schema requires an explicit database
  reset is replaced.
- A migration is not a compatibility path and takes no retirement row: the floor
  absorbs it when a release moves the floor
  (`docs/guidance/repository/package-versions.md`, "Compatibility paths retire on a
  schedule").
- No interface is owed compatibility before 1.0.0. The repositories' Python names
  change with their packages' bumps.

What each released database holds and what each chain appends is Q2.

Rejected:

- Creating the store empty and leaving released rows in their old tables behind a
  reader that falls back to them. It is two mechanisms for one concern and a
  compatibility path with no end.
- Requiring a fresh database. It discards accepted deals, verified payments and
  refunds in flight.

### D9 — No change gates this one

Nothing here needs what another open change lands. The admission core is installed by
the kit, the kit's settlement lookup is public, and a table moves without a shared
route set. `kit-owned-storefront-shell` and `unify-vm-and-bare-metal-storefronts` are
related: the first decides where the shared client's package stands (Q4), the second
puts two of the three tables in one database (Q6). Each is met by a design that holds
in either order, not by waiting.

Rejected: recording a dependency on `kit-owned-storefront-shell`, as the change index
did. It was recorded for a middleware set the shell would apply, and the kit applies
the admission core today.

### D10 — Nothing here needs a real host or a GPU

Nothing touches the Ansible layer, an executor, or how an adapter runs one. The change
is proven on migrated databases and through each storefront's application over its
typed client, and the mock-provisioned lanes run a deal of each domain over the store.

## Open Questions

Each is decided in this change's design session.

### Q1 — The store's shape and its one status vocabulary

Four things make the shape: which kit owns the store, its columns, its statuses, and
how a domain's progress table takes part in the writes that must be serialized.

**Home.**

- (a) `kit/settlement-runtime`, beside `SettlementLookup` and the kit's admin route
  service, which are what read evidence across domains. The kit's migrations module
  already contributes to every storefront chain.
- (b) A kit of its own. `move-escrow-into-alkahest` proposes to move the obligation
  journal and the servicing worker, which are escrow-shaped, inside Alkahest's kit;
  evidence is mechanism-neutral and would be what stays.
- (c) `kit/storefront`, as part of what every storefront composes. It would hold a
  table, which it does not today.

**Columns.** The three tables as rows of one, on the columns they share:

```text
negotiation_id  mechanism           agreement_sha256  settlement_ref  status     evidence
neg-01          alkahest.v1         9f2c…             0x51ab…         verified   {"schema":"vm.settlement-evidence.v1",…}
neg-02          arkhai.payments.v1  41d0…             NULL            pending    {"schema":"vm.settlement-evidence.v1",…}
neg-11          arkhai.payments.v1  77aa…             pay-0042        refunding  {"kind":"api_credits.settlement-evidence.v1",…}
neg-21          alkahest.v1         c03e…             NULL            pending    {…bare metal's payload…}
neg-22          alkahest.v1         5b19…             0x77f0…         verified   {…bare metal's payload…}
```

Two columns exist in one table only. Bare metal has `created_at` and `updated_at`; the
store either keeps both, with a VM or API-credit row carried from a table that has
none taking the migration's instant or null, or drops them. Bare metal checks
`json_valid` on its payload; the store either checks it for every row or for none.
Whether a row records which registration it belongs to is not needed to find it,
since the negotiation's thread carries the binding.

**Statuses.**

| Today | VM | API credits | Bare metal |
|---|---|---|---|
| Accepted, settlement not verified | `pending` | `pending` | `accepted` |
| Verified | `verified` | `verified` | `settlement_verified` |
| Admitted by the table, written by no source found | — | `failed` | `failed` |
| Refund intent recorded | `refunding` | `refunding` | `refunding` |
| Refunded | `refunded` | `refunded` | `refunded` |

- (a) `pending`, `verified`, `refunding`, `refunded`. Bare metal's `accepted` becomes
  `pending` and its `settlement_verified` becomes `verified`. There is no `failed`.
- (b) The same four and `failed`, kept because two tables admit it. It would be a
  state with no writer and no transition out.
- (c) Bare metal's names, `accepted` and `settlement_verified`, since bare metal alone
  writes a row at acceptance, before any payment is pending.
- (d) The status stays the domain's string, as `SettlementEvidence` is specified
  today, and the kit owns only the refund transitions. One table would hold three
  vocabularies, and the unsettled scan could not be written once.

Under (a), (b) and (c) the kit prescribes the statuses and their transitions, which
`market-composition`'s "Core evidence shape and domain payload ownership" assigns to
the domain. That requirement is modified: the payload stays the domain's, the status
becomes the store's.

Bare metal's settle response reports `settlement_verified` as a literal
(`BareMetalSettleResponse`, `arkhai_bare_metal_storefront/models.py`). That is the
route's wire value and does not change with the column; the route maps it.

**Transitions, where the copies differ.**

| Transition | Copies today | One rule |
|---|---|---|
| A row first exists | At acceptance (bare metal) or at the first save (VM, API credits) | At acceptance for every deal, or at the domain's first save |
| Refund intent | From `verified` only (VM, API credits) or from any status but `refunded` (bare metal) | From `verified` only, so an unpaid deal never acquires refund intent, or bare metal's wider rule |
| Abandon intent | Back to `verified` (VM, API credits) or to a status the caller passes (bare metal) | Back to the status the intent was recorded from, which the store remembers |
| Refunded | From `refunding` (VM, API credits) or also from `accepted` and `settlement_verified` (bare metal) | From `refunding` only, or bare metal's wider rule |

Bare metal's wider rules may be load-bearing: its refund path may reverse a deal whose
evidence was never verified. The design session reads its callers
(`settlement_service.py`, `deal_controls.py`) before choosing.

When a row first exists decides what the unsettled scan reads. With a row at
acceptance for every deal the scan reads the store alone, and the cutover writes a
`pending` row for every accepted thread of a released VM or API-credit database that
has none, with a payload each domain must be able to build before any settlement. With
a row at the domain's first save nothing is synthesized and bare metal's acceptance
write is simply its first save, and the scan reads `negotiation_threads` to find an
accepted deal with no row, so a kit's query joins a table core's migrations declare
(Q3).

**The serialized writes.** Each copy decides a refund against the start of delivery
with one write that reads the evidence row and the domain's progress table together.
With the evidence in a kit's table and the progress in a domain's:

- (a) The store records the claim. Starting delivery is an operation of the store,
  which succeeds only while the evidence is `verified` and marks the row as claimed;
  the domain creates its progress row after. The unsettled scan then needs no domain
  table: `verified` and unclaimed is "delivery never started".
- (b) The domain's transaction spans both tables. The store exposes its operations on
  a connection the domain holds, and the domain's delivery insert and the store's
  check run in one transaction, as today. The scan stays a domain query joining the
  kit's table, which Q3 must then allow.
- (c) The store takes a hook. The domain supplies a function of a connection that
  says whether delivery has started, and the store calls it inside its own
  transaction.

Under (a) the API-credit scan's third case, verified evidence whose issuance is still
provisioning, is not the store's scan to find; it belongs to that domain's own
recovery.

Recommended: the home (a); the columns the six shared ones and both timestamps, with
`json_valid` checked for every row; the statuses (a); a row first written at the
domain's first save, which synthesizes no evidence; refund intent from `verified` only
unless bare metal's callers need the wider rule; and the serialized writes (a). The home
would move to (b) if `move-escrow-into-alkahest`'s design has by then settled that the
journal leaves `kit/settlement-runtime`.

### Q2 — The roll-forward migration, and what each released database holds

What a database of each release holds when the migration meets it:

| Database | Evidence table | Statuses it can hold | Obligation columns on `escrows` | Thread bindings |
|---|---|---|---|---|
| VM storefront, 0.3.0 or 0.4.0 | `vm_settlement_evidence`, referenced by `vm_delivery_records` | `pending`, `verified`, `refunding`, `refunded` | Present; `idx_escrows_obligation_ref`, `idx_escrows_negotiation_obligation` | Set |
| API-credit storefront, 0.3.0 or 0.4.0 | `api_credit_settlement_evidence` | `pending`, `verified`, `refunding`, `refunded`; `failed` admitted | Present; `idx_credit_escrows_obligation_ref`, `idx_credit_escrows_negotiation_obligation` | Null |
| Bare-metal storefront, 0.3.0 or 0.4.0 | `bare_metal_settlement_records`, one row per accepted deal | `accepted`, `settlement_verified`, `refunding`, `refunded`; `failed` admitted | Absent | Set |

A 0.3.0 database is adopted first and then runs every migration after the baselines,
so the two releases take one path. A fresh database takes it too: its domain's
baseline, which is never edited, creates the domain's evidence table, and the cutover
retires it empty. The baselines stop creating the three tables when a release moves
the floor.

**Who declares what.** A kit names no domain's table, and a table two chains create
under two identifiers is created twice when the chains meet, which is what
`unify-vm-and-bare-metal-storefronts`' persistence question has to reconcile for deal
servicing's tables.

- (a) The kit declares one migration that creates the store, listed by every chain
  under one identifier. Each domain declares its own migration that carries its
  table's rows and retires the table.

  ```text
  VM chain            …, settlement_evidence_store, vm_evidence_into_store
  API-credit chain    …, settlement_evidence_store, api_credit_evidence_into_store
  bare-metal chain    …, settlement_evidence_store, bare_metal_evidence_into_store
  ```

  The identifiers here are illustrative.
- (b) As (a), and the kit exports the cutover itself as a function of the source
  table's name, its column names and its status map. Each domain's migration is that
  function with the domain's three values, so the validation, the atomic write and the
  refusal are written once.
- (c) Each domain's migration creates the store if it is absent and carries its rows.
  It needs a second migration that tolerates an object already present, where the
  specification allows one such migration per chain, and it is the doubly created
  table again.

**What becomes of the old table.**

- (a) It is dropped by the migration that carries its rows, which frees space and is
  followed by the compaction the engine already runs. The introductions' move into
  custody did the same. An older image cannot serve the migrated database in either
  case, since it refuses it as ahead, and rollback is the backup taken before the
  upgrade.
- (b) It is kept, empty of meaning, until a later release drops it: expand in one
  release and contract in the next, which is the engineering guidance's default for a
  non-additive change (`docs/guidance/engineering/persistence.md`, "Schema changes").
  Nothing would read it in between, since no two versions share a database.

**The VM delivery table's foreign key.** `vm_delivery_records.negotiation_id`
references `vm_settlement_evidence`. Retiring that table means rebuilding
`vm_delivery_records`, and SQLite ignores `PRAGMA foreign_keys` inside the engine's
transaction (`openspec/specs/deployment-state/architecture.md`, "The baseline and
adoption").

- (a) Rebuild it with no foreign key. The rule it held, no delivery record without
  verified evidence, is held by the serialized write of Q1.
- (b) Rebuild it with the key pointing at the kit's store. A domain table would then
  constrain a kit's, which Q3 would have to allow.

The API-credit and bare-metal progress tables have no such key.

**A row the store cannot hold.** Under Q1's statuses (a), a row in `failed` has no
status to take. No source in the tree writes it, and bare metal's save passes whatever
status its caller built. The design session confirms against the two release tags'
sources that no path builds evidence with `failed` before choosing between:

- (a) refusing the database, naming the negotiation and changing nothing; and
- (b) keeping `failed` in the vocabulary so every admitted row is carried.

**How each is proven.** Each chain's migration is tested from a database built from
its floor fixture's `ddl.sql`, holding a row in every status the table admits, a
payment row with no reference, and for the VM chain a delivery record; a rerun changes
nothing; and an adopted database ends with the snapshot and ledger of a fresh one
(`docs/guidance/repository/migration-chain-tests.md`).

Recommended: who declares what (b); the old table (a), with the design session
confirming that the guidance's expand-and-contract default is met by the rule that no
two versions share a database, or else (b); the foreign key (a); and for `failed`,
(a) once the released sources are confirmed to write none.

### Q3 — Where a domain may touch a shared table

What domains do to shared tables today:

| Touch | VM | API credits | Bare metal |
|---|---|---|---|
| DDL | Adds two columns and two indexes to `escrows` | The same, under two other index names | None |
| Write | `bind_escrow_obligation` on `escrows` | The same | Only through core's accessors, `insert_escrow` among them |
| Read by join | `negotiation_threads` in the unsettled scan; `storefront_listing_bindings` | `negotiation_threads` in the unsettled scan; `listings` and `storefront_listing_bindings` at startup | `negotiation_threads`, `storefront_listing_bindings`, `listings` |

**The rule.**

- (a) No DDL and no write; a read by join is allowed. A domain's chain creates and
  alters only the domain's tables. A domain writes a shared table only through its
  owner's accessor. A domain's query may join a shared table to read it.
- (b) Nothing by SQL. A domain reads a shared table through its owner's accessor too.
  A scan that filters across a shared table and a domain's table before its limit
  would be composed in Python or need a seam in the owner, and the filter-before-limit
  property would be the seam's to keep.
- (c) No general rule; each touch is an exception stated beside the capability.

The rule covers a kit's store as it covers a domain's client: under Q1 the evidence
store's scan joins `negotiation_threads` unless a row is written at acceptance.

**The obligation columns.** D3 settles that `escrows`' owner declares them. The
baselines cannot change, and the databases differ:

```text
                       columns on escrows                  index names
VM database            obligation_ref, obligation_index    idx_escrows_obligation_ref, idx_escrows_negotiation_obligation
API-credit database    obligation_ref, obligation_index    idx_credit_escrows_obligation_ref, idx_credit_escrows_negotiation_obligation
bare-metal database    neither                             —
```

Bare metal reads and writes `escrows` rows through core's client, so core's shared
column list cannot name the two columns while a bare-metal database lacks them. And a
bare-metal database that gains them before it joins the compute chain fails the VM
baseline there, whose `ALTER TABLE escrows ADD COLUMN` meets a column that exists
(Q6).

- (i) Core's client carries the accessor, which reads and writes the two columns in
  its own statements, and the shared column list stays as it is. Only a storefront
  whose baseline adds the columns calls the accessor. The API-credit chain composes a
  core-exported migration that drops its two indexes and creates them under the VM's
  names, as the site ledger's index repair is composed by one chain alone
  (`openspec/specs/deployment-state/architecture.md`, "The baseline and adoption").
  A bare-metal database is untouched. Core then holds an accessor for columns its own
  migrations do not create, until a release moves the floor and the columns join
  core's baseline.
- (ii) Every database gains the columns: core declares one migration every chain
  composes, which adds them where they are absent and converges the index names, and
  core's column list names them. It is a second migration that tolerates an object
  already present, where the specification allows one, and it is the collision with
  the VM baseline above unless unification lands first.
- (iii) The columns go. The journal already holds an obligation's reference, its
  index and its escrow's uid, so the accessor's rule, an escrow is bound to one
  obligation and never rebound, is held against `settlement_obligations`, and the two
  columns and their indexes are dropped. The design session confirms first that the
  journal's row exists by the time each storefront binds its escrow.
  `move-escrow-into-alkahest` re-homes `escrows` in any case.

Recommended: the rule (a), and the obligation columns (i), moving to (iii) if the
journal's row is confirmed to exist in time, since it leaves one record of the binding
in place of two.

### Q4 — Whether the shared persistence client leaves the role package

`core_storefront.SQLiteClient` is 4,091 lines over the tables core's migrations
declare, in the storefront role's composition. After `kit-owned-storefront-shell`'s
carve-out that package keeps the role's persistence, migrations and identity
authority, and no kit may import it. A kit-owned store therefore does not use it, and
a kit runtime or route service reaches the shared tables only through what a
composition hands it.

- (a) It stays. The role's client keeps the shared tables and gains the one obligation
  accessor (D3), unless Q3 removes the columns. The evidence store is a repository of
  its kit over the database's path, as the settlement journal's is
  (`market_settlement_runtime/sqlite_repository.py`). A domain's client subclasses the
  role's to add accessors for the domain's own tables and nothing else.
- (b) It moves to a kit, with its migrations, so that kit code can hold it. It is a
  second package move of the role's composition on top of the shell's carve-out, about
  4,800 lines with every storefront's imports, and it empties `core/storefront` of
  most of what the carve-out leaves.
- (c) It is divided by owner: each kit that runs a concern takes the accessors of the
  tables it reads, as the settlement kit holds its journal's. That is where kit-owned
  stores lead, and it is several changes' worth.

Recommended: (a). This change adds one kit-owned store and does not need the shared
client to move. If the design session wants (c) tracked, it is recorded as an unowned
gap, not started here.

### Q5 — The API-credit thread binding

A listing's binding and a thread of each storefront today, with illustrative values:

```text
storefront_listing_bindings   listing_id=lst-credits-1  site_id=<site>  offering_mode=api_credits  domain_identity=<contract>  contract 1.0
negotiation_threads (VM)      negotiation_id=neg-01  domain_listing_id=lst-vm-7       site_id=site-a  offering_mode=vm  …
negotiation_threads (credits) negotiation_id=neg-11  domain_listing_id=NULL  site_id=NULL  offering_mode=NULL  …
```

**Where the copy is made.**

- (a) In the API-credit adapter's `_persist_opening`, as the VM and bare-metal
  adapters do. Three adapters then make the same call, and a fourth can omit it.
- (b) In the kit negotiation runtime, when it persists an accepted opening, before it
  calls the domain's hook. No adapter makes the call, and the VM and bare-metal
  adapters keep only their own checks on the copied binding.

**Threads a released database holds.** Every API-credit listing has a binding, and a
thread records the listing it was opened against, so each thread's binding can be
derived. The design session confirms which column a released API-credit thread holds
its listing in.

- (i) A migration in the API-credit chain fills the six columns of every thread whose
  listing has a binding. Every thread then has one, and a reader needs no null case.
- (ii) Existing threads keep their nulls, and a reader treats a thread without a
  binding as unbound. Nothing reads an API-credit thread's binding today.

Under (i) the migration writes a shared table from a domain's chain, which Q3's rule
(a) forbids as written. Either core exports the backfill and the API-credit chain
composes it, as with the obligation indexes, or Q3's rule names it.

Recommended: (b) and (i), the backfill exported by core.

### Q6 — The order against `unify-vm-and-bare-metal-storefronts`

That change puts VM's and bare metal's tables in one database. Nothing in either
change needs the other, so this is not a dependency; it decides how many chains this
change's migrations are written and proven for.

- (a) **This change first.** Three chains each gain the store and their own cutover,
  as in Q2. Unification's fixed compute chain then lists both domains' cutovers:

  ```text
  compute chain   baselines:  core, settlement, contact-exchange, pool-overrides, vm, bare_metal
                  migrations: …, settlement_evidence_store, vm_evidence_into_store, bare_metal_evidence_into_store
  ```

  A VM database past this change has bare metal's baseline and cutover pending: the
  baseline creates an empty `bare_metal_settlement_records`, and the cutover carries
  no row and retires it. A bare-metal database is the mirror case. Bare metal's chain
  test moves to the compute chain with its migration.
- (b) **Unification first.** Two chains remain, the compute storefront's and API
  credits'. The compute chain's cutovers are written once, for a database that may
  hold rows in either table or both. This change then waits on Goal 3's change, which
  is itself recorded as waiting on the storefront shell.
- (c) **Designed together, landed in either order.** The two design sessions agree
  the three things the order would otherwise decide: the store is created by one
  kit-declared migration under one identifier; each domain's cutover carries its own
  identifier and succeeds on an empty table; and no migration adds to a bare-metal
  database what the VM baseline adds later (Q3). Whichever change is ready lands.

Under every alternative two live databases are not merged, and API credits' chain is
the same.

Recommended: (c). The three points cost nothing to hold, they are what makes (a) safe,
and they leave neither goal waiting on the other.

### Q7 — Provisional answers

Each follows from something settled or from the nearest precedent, and is confirmed or
moved in the design session.

- **Requirements this change modifies**, their deltas written once Q1 to Q5 settle.
  `market-composition`: "Core evidence shape and domain payload ownership", and one
  added requirement for the kit-owned store. `deployment-state`: "Domain payment
  persistence is role-owned", which keeps "domain receipt" under the storefront's own
  migrations, and "Composition-owned migration ordering", if Q3 adds what a domain's
  chain may contain. `vm-storefront-fulfillment`: "VM evidence and delivery progress
  are not payment escrows". `api-credits`: "API-credit settlement evidence has
  independent persistence". `physical-provisioning`: "Bare-metal evidence is
  independent of escrow rows". Each of the last three loses its explicit-reset
  sentence (D8).
- **Scenarios this change makes true.** `storefront-publication`, "A listing's origin
  site is not its admission authority", scenario "An unbacked listing enters a
  negotiation", for API credits. `market-composition`, "An extracted concern leaves no
  domain-local implementation", for settlement evidence.
- **The wire is unchanged.** No route's model changes. A settle response's status is
  mapped from the store's by the route that reports it.
- **Test levels.** The store is proven as library integration in its kit: the
  transitions, the conflict refusals, the race between refund intent and delivery
  start, and the unsettled scan, over a database migrated through the kit's own
  migrations. Each chain's cutover is proven by its chain test from the floor fixture
  (Q2). Each storefront's application tests run a deal of each mechanism over the
  store through the typed client, and its store-open test shows that opening the
  store creates nothing. The lanes add no scenario.
- **Version bumps.** Each package whose contents change takes one bump: the kit that
  gains the store, `arkhai-core-storefront`, and the three storefronts.
- **Documents.** `docs/development/ARCHITECTURE.md`, "Settlement servicing", says the
  kit holds settlement evidence; `docs/development/DEPLOYMENT_AND_CONFIG.md`,
  "Migrations at startup", gains the cutover; `docs/operator-handbook.md`, "Upgrading
  a deployment", says what the upgrade carries and what it refuses;
  `docs/guidance/repository/service-databases.md` gains the rule of Q3;
  `docs/development/ROADMAP.md`, Goal 4, loses the gap.
- **Current-state text this change rewrites when it lands.**
  `docs/development/ROADMAP.md`, Goal 4: "VM, bare metal, and API credits supply only
  their settlement-evidence lookups and delivery status", and "a persistence client
  beside core's".

### Q8 — Implementation cadence

Recommended: three rounds. First, the store in its kit with its migration, its
repository and its tests, and the kit's lookup reading it; one session. Second, each
storefront's cutover and its repository's removal, the VM storefront first as the one
with a delivery table keyed to its evidence, then API credits, then bare metal; two
sessions. Third, the obligation accessor and index names, the thread binding and its
backfill, and the rule in the guidance; one session. Under Q6 (b) the second round's
VM and bare-metal parts are one cutover in the compute chain.

## Verification

Provisional levels are in Q7. The acceptance is that no migrated storefront database
holds a settlement-evidence table of its domain's and no storefront package holds a
repository over one, that a database built from each storefront's 0.3.0 floor fixture
with rows in every status the store admits upgrades with every row carried, and that
each lane's deal completes over the store. Nothing here is proven on a real host
(D10).

## Design promotion record

| Accepted decision | Permanent location |
|---|---|
| D1 the change is settlement persistence, under Goal 4 | `docs/development/ROADMAP.md`, Goal 4; `docs/guidance/repository/service-databases.md` |
| D2 one kit-owned settlement-evidence store | `openspec/specs/market-composition/spec.md` and `architecture.md`; `openspec/specs/vm-storefront-fulfillment/spec.md`, `openspec/specs/api-credits/spec.md`, `openspec/specs/physical-provisioning/spec.md`; `docs/development/ARCHITECTURE.md`, "Settlement servicing" |
| D3 the obligation columns and their accessor are declared once | `openspec/specs/deployment-state/spec.md` and `architecture.md`, "State ownership"; `docs/guidance/repository/service-databases.md` |
| D4 the API-credit thread binding | `openspec/specs/api-credits/spec.md` |
| D5 request authentication is not this change's | None: `openspec/specs/marketplace-identity/architecture.md`, "The admission core", states it |
| D6 the contracts carve-out is the shell's | None: the change index records it while both changes are open |
| D7 bare metal's tables, not its program | None: follows from `unify-vm-and-bare-metal-storefronts`' D10, which that change promotes |
| D8 every released database rolls forward | `docs/development/DEPLOYMENT_AND_CONFIG.md`, "Migrations at startup"; `openspec/specs/deployment-state/migration-chains.md`; `docs/operator-handbook.md`, "Upgrading a deployment" |
| D9 no change gates this one | None: the change index records it |
| D10 no real host or GPU | None: stated with the verification above |
