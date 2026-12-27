# Design: preserve-listing-close-retry-state

## Context

Every storefront closes a listing as its seller through `PublicationRuntime.close`
(`kit/capacity-publication/src/market_capacity_publication/publication.py`). It writes
the listing through `update_listing`, then sends the close to registries and records
each one's outcome.

- **The listing write.** `write_listing_update`
  (`core/storefront/src/core_storefront/sqlite_client.py`) keeps the seller as the
  reason when a listing its seller closed is closed again, and stamps `updated_at` on
  every call. It runs in the caller's `BEGIN IMMEDIATE` transaction.
- **The registries.** `_registries_to_target` selects the registries whose publication
  record is not `unpublished`, and every configured registry when it finds none. After
  a complete close every record is `unpublished`, so a repeat selects them all.
  `upsert_publication` then writes a new `published_at`, and `failed` for a registry
  that did not answer.
- **The answer.** The close answers `closed` when at least one registry it sent to
  took it, and `error` when none did.

With a close, a later pause, and the close's exact retry, injected time moving between
them, the API-credit storefront shows:

| Registries | Listing `updated_at` | Publication record | The retry's answer |
|---|---|---|---|
| Disabled | rewritten | none | `skipped`, as the first |
| Enabled, reachable | rewritten | `published_at` rewritten | `closed` |
| Enabled, unreachable at the retry | rewritten | `unpublished` becomes `failed` | `error` |

The API-credit storefront declares the close `RERUN`, because a seller's close is
terminal there (`domains/apicredits/storefront/src/apicredits_storefront/admission.py`):
its resume publishes a closed listing without reopening it. The VM and bare-metal
storefronts, whose resume reopens a seller's close, declare it `RECORDED`.

The release record's latest tag is `marketplace-v0.5.0`
(`git log --tags --no-walk`). It carries this close and this declaration.

The replay guard (`tools/request-replay/src/request_replay/guard.py`) resolves a
retry by the resolution its row stored, and builds the attempt from the incoming
declaration. So a released `RERUN` row retried under `RECORDED` is reclaimed and
dispatched again; the attempt records its outcome on a row still marked `rerun`,
which no later retry can replay or reclaim, and each is answered
`request_in_progress` until the row expires.

## Goals / Non-Goals

**Goals:** a repeated close leaves what a completed close recorded as it was, at the
listing and, where the publication records can be read, at the registries; an exact
retry of the API-credit close is answered with its first attempt's outcome, as the
compute storefronts' is, or with an unknown outcome where none was recorded, and runs
nothing; a new close and each publication pass still repair a registry whose record
disagrees (D2 gives what they do not reach); the first close is unchanged; the proof
does not depend on when its calls fall.

**Non-Goals:** a seller's reopen in the API-credit storefront, a timed publication
pass, and any change to convergence, the registry sweep, or listing policy.

## Decisions

The owner directed the change to continue and asked to be brought only the decisions
that need them, relayed by the coordinator. The owner chose D1, in the triage of design
review 08. D2 to D6 were settled as recommended under that standing direction, as
amended by the triages of design reviews 04, 08 and 13.

### D1 — The API-credit close is declared `RECORDED`

An exact retry of the close is answered with the outcome of its first attempt, for the
authority's retention, and runs no handler (D5 covers a request admitted before this
declaration), as the VM and bare-metal storefronts
already declare it. It therefore writes nothing after any later write, an
administrator's resume among them, and the shared close needs to know nothing of
retries. A seller who wants the close made again, after a failed answer or to repair a
registry, sends a new request.

The costs are the declaration's own
([marketplace identity, "Each route declares how an exact retry is resolved"](../../specs/marketplace-identity/spec.md#requirement-each-route-declares-how-an-exact-retry-is-resolved)).
A first answer of `error`, or a signed 500, is replayed for the retention although the
registries may since have been repaired. An attempt that ended without recording an
outcome is answered `exact_retry_outcome_unknown`: the seller reads the listing and
sends a new close, which repairs (D2). The close needs no further read, being
idempotent once it recognises a repeat (D3).

This takes over, for the API-credit storefront alone, the declaration
`kit-owned-storefront-shell` proposes for every storefront (its D13).

Rejected:

- **Keeping `RERUN`, the retry only reading.** The listing's closed state recognises
  the repeat, and `marketplace-identity` requires such a repeat be answered as a first
  request would be in the current state. A retry that may not write cannot do that: a
  new close might send again and answer `closed` where the records answer `error`.
- **Keeping `RERUN` and amending `marketplace-identity` to admit such a re-run.** It
  loosens a rule every `RERUN` route follows.
- **Keeping `RERUN`, the retry sending as a new close does.** After a later write, an
  API-credit resume among them, it writes, which `RERUN` does not allow.
- **Holding the test's time still.** The test would pass over a storefront that breaks
  the requirement.

### D2 — A repeated close repairs only what is missing

The listing write says whether the listing already held this close (D3). **A repeated
close** — a seller's close under a new request ID, or a reconciliation close — leaves
the listing as it is and repairs:

| A configured registry's record | The repeat |
|---|---|
| `unpublished` | sends it nothing and leaves its record |
| any other status | sends it the close and records the outcome |
| none, while another configured registry has one | sends it nothing |

Where no configured registry has a record, or the records cannot be read, it sends to
every configured registry, as a first close does: a failed record write leaves that
state. Where every record at the configured registries is `unpublished`, no client is
opened. It answers `closed` where a configured registry's record is `unpublished`,
whatever the others answer it, so that the answer keeps the meaning the first close's
had; otherwise by the answers of those it sends to; `skipped` with publication
disabled.

A registry with no record beside one with a record is convergence's case: convergence
resends only where a record disagrees
([storefront publication, "Registries converge on each listing's local status"](../../specs/storefront-publication/spec.md#requirement-registries-converge-on-each-listings-local-status)),
and the registry sweep closes what a registry holds open with none. Sending there
could record a `failed` outcome, for a registry that never held the listing, that
every pass would then resend. Only configured registries are read: a record at a URL
no longer configured can never be repaired.

The narrower selection applies to a repeat alone. A close that changed the listing
selects as today, which this change leaves as it is: an `unpublished` record beside an
open listing is sent the close only where no configured registry's record is otherwise,
and the registry sweep is the backstop for one that still holds the listing open.

What repairs a registry that missed the close depends on the records:

| The configured records | A new close reaches it | A publication pass | The sweep |
|---|---|---|---|
| its own disagrees | yes | yes | where the registry holds the listing open |
| none at any registry | yes, with every configured registry | no | where it holds it open |
| unreadable | yes, with every configured registry, those that already took the close included | no, while unreadable | where it holds it open |
| none for it, one for another | no | no | where it holds it open |

The API-credit
storefront makes its passes only within capacity reconciliation: when a site poller
first positions itself, when a site's event feed resets, and on each capacity event.
The sweep runs only there too. No deadline bounds that, and a quiet storefront makes no
pass. A new authorized close is the immediate repair of what it reaches above, with the
errors any close has. A timed pass is an unowned gap in the change index.

Rejected:

- **Leaving the registries out of repeat recognition.** A repeat would still rewrite
  `published_at` and could still turn a converged record into a failed one.
- **Sending nothing on any repeat.** A seller would have no immediate way to repair a
  registry that missed the close.
- **A first close that also sends to every registry holding a record.** It changes a
  first close, which this change leaves alone.
- **A timed publication pass for the API-credit storefront, here.** A new loop with
  its own controls, more than this repair needs.

### D3 — The listing write recognises the repeat, and says whether it wrote

`write_listing_update` writes nothing when all of these hold: the status asked for is
`closed`; the listing is stored closed with the reason this write would record, after a
seller's close has kept its own; and no other column is supplied. A supplied
`updated_at` is not another column: it dates a change, and there is none. It returns
`False` only where it recognised such a repeat, and `True` otherwise, a listing the
database does not hold included, for which its `UPDATE` changes no row as today. A
read or write that fails raises as a failed write does today, so no registry is told.
`update_listing` returns that to its caller, and
`PublicationRepository.update_listing` requires the answer.

```python
wrote = await repository.update_listing(
    listing_id="listing-1", status="closed", closed_by="seller"
)
# open, or closed by reconciliation -> True: a first close
# already closed by its seller      -> False: a repeat
```

| Stored | Asked | Written |
|---|---|---|
| open | closed by either | yes |
| closed by reconciliation | closed by its seller | yes: the reason changes |
| closed by its seller | closed by its seller | no |
| closed by its seller | closed by reconciliation | no: the seller's reason is kept |
| closed by reconciliation | closed by reconciliation | no |
| closed | closed, with another column | yes |

It sits here because the rule that a seller's reason is kept already does, and because
the read and the write share one transaction, so no writer comes between them. A
reconciliation close repeated is covered by the same comparison; excepting it would
take a condition of its own to keep a write that changes only a date. No
query orders or selects listings by `updated_at`.

Callers of the write, and what each does with the answer:

- `PublicationRuntime.close` decides by it what a repeat does (D2).
- `PublicationRuntime.reopen` and the compute storefronts' own calls — listing
  refreshes, the VM storefront's capacity-event close and reopen, its claim and refund,
  its delivery and its failure policy — need nothing of it and ignore it. The claim closes a listing for reconciliation with a date of its own, and on a
  listing already closed now leaves it as it was.
- `PublicationRuntime.reconcile` goes through `close` and counts a repeat as `closed`,
  as today.

`upsert_listing` replaces the whole row and is not a repeated close; it is unchanged.

Rejected:

- **Reading the listing in the kit before the write.** Another writer can come between
  the two, and the closure rule would be judged in two places.
- **A check in the API-credit storefront.** The compute storefronts would keep the
  rewrite, and the rule would be a domain's to remember.

### D4 — One requirement is added, proven at the lowest level that shows it

`storefront-publication` gains "A repeated close changes nothing a completed close
recorded". `marketplace-identity` governs what a `RECORDED` route does and is not
changed; the new requirement states what the close does, and that the seller's close
route is answered from its recorded outcome. Its registry and answer statements govern
a close made through the publication lifecycle with publication enabled; a direct
listing write, such as the VM escrow claim's, sends nothing, as today.

- The listing write's cases, D3's table and a listing the database does not hold, by
  library integration over real SQLite:
  `core/storefront/tests/integration/test_listing_closure.py`.
- D2's selection and answers, by library integration in `kit/capacity-publication`,
  over the real `SQLiteClient` and a registry double: two registries with mixed records
  and with one recorded and one not, no record, unreadable records, a repeat after the
  records turned `published`, a local read or write that fails, which calls no
  registry, and the convergence pass that repairs a missed close. The
  kit has only unit tests today, so it gains an integration directory beside them,
  which its test configuration takes in. Its unit doubles give D3's answer.
- The route, by application integration through the canonical client:
  `domains/apicredits/storefront/tests/integration/test_exact_retries.py`. The close
  leaves the double-dispatch cases, which prove `RERUN` routes. Injected time moves
  before the later write and again before the retry. With a registry converged and with
  one unreachable at the first close, after a pause and after a resume, the exact retry
  answers the first response, changes nothing and calls no registry; a new close
  repairs the registry that missed it.
- The registry double reaches the listing routes through the composition root.
  `ApiCreditCompositionSeams` gains a registry-client factory, defaulting to
  `_make_registry_client`; the lifespan holds it in the container as it holds its
  other services and clears it at shutdown; `build_publication_runtime` uses it, and
  `_make_registry_client` where no lifespan holds one. Production composes as today,
  and no test of the composed application patches the publication module
  ([`test-seams.md`, "Injected collaborators"](../../../docs/guidance/engineering/test-seams.md#injected-collaborators)).
  The proof counts the double's calls immediately before and after each exact retry
  and finds no new one.
- Startup's dispute-descriptor read keeps its own production client. The test's
  fixture isolates it: registry URLs under `.invalid` with their authority pins, and
  `use_registry_dispute_authorities` off, so startup builds a client and reads no
  registry.
- The declaration change (D5), by library integration in `tools/request-replay`, over
  each of its stores with injected time: from a released `RERUN` row, two `RECORDED`
  retries are each told the outcome is unknown and dispatch nothing, the row unchanged;
  a held lease is in progress and changed content is changed reuse; at the row's expiry
  the retry is expired; and a retry under `RERUN` again, as after a rollback, reclaims
  the row as released code does.

No test sleeps or reads the wall clock to cross a second.

### D5 — A replay row admitted before the upgrade is never dispatched again

`marketplace-v0.5.0` admitted the API-credit close as `RERUN`, and its rows are
retained until they expire. Such a row records no outcome, so what its attempt did is
not known. Where the incoming declaration is `RECORDED` and the row is `RERUN`, the
replay guard never reclaims it:

| The retained `RERUN` row | An exact retry is answered |
|---|---|
| its lease held | `request_in_progress` |
| no lease held | `exact_retry_outcome_unknown`, as often as it is retried |
| expired | `exact_retry_expired`, its origin being past a first use |

Authentication, the changed-content refusal and each expiry stay as they are. The guard
takes the store's concluding write before answering unknown, as for a recorded row, so
the answer does not precede a transaction the attempt holds on the same SQLite
database; that write leaves a `RERUN` row unchanged. The seller reads the listing and,
if they still want the close or a repair, sends a new authorized request, which closes
or repeats as D2 and D3 say. This is what `marketplace-identity` already requires of a
`RECORDED` request with no recorded outcome, so it changes no requirement, stored form
or other resolution.

After a rollback, the released code reads the untouched `RERUN` row and runs it again
as it always did, and reads a row admitted as `RECORDED` by the resolution it stored,
answering its recorded outcome or an unknown one.

A listing or record an earlier retry rewrote stays as it is, being valid. Read against
`marketplace-v0.5.0`, no stored form, message or configuration key changes, so no
migration is built.

`arkhai-core-storefront` takes a minor version, for the answer its listing write gains.
`arkhai-kit-capacity-publication` takes a minor version, since a repository composed
into it must now give that answer. `arkhai-apicredits-storefront` takes a minor
version, since how its close answers an exact retry changes. `arkhai-request-replay`
takes a patch version, and the API-credit storefront raises its floor to it, so it
cannot compose with a guard that would dispatch the row. Packages pinning either of the
first two exactly move the pin and take a patch version, unless they already take more.

Rejected:

- **Leaving the row to be reclaimed once more.** The guard then records an outcome on a
  `RERUN` row, and every later retry is told the request is in progress.
- **Promoting the row to `RECORDED` through one final attempt.** It dispatches a request
  again, and needs a store step that rewrites a row's resolution.

### D6 — Implementation cadence

One round, one session: the listing write, the runtime's selection and answer, the
route's declaration, the replay guard's rule for a retained row, their tests, the
composition seam, and the version and pin moves.
The runtime depends on the write's answer, and neither is worth a review alone.

## Risks / Trade-offs

- **A record that wrongly says `unpublished`.** A repeat trusts it and sends nothing.
  Convergence trusts it too; the registry sweep, which reads the registries
  themselves, closes such a listing on a later pass.
- **A missed close can stay advertised.** On the API-credit storefront, until a
  capacity event, a feed reset, a restart or, where it reaches the registry, a new
  close. A registry with no record beside one with a record waits for the sweep (D2).
- **A retry across the upgrade learns nothing.** It is told the outcome is unknown, and
  the seller reads the listing (D5).
- **A replayed answer can be stale.** An exact retry repeats a first `error` after the
  registry has been repaired; reading the listing or a new close tells the present
  state (D1).
- **A seller can no longer force a resend by closing again** once every record says the
  registry took the close. The sweep is the repair for that case.

## Open Questions

None.
