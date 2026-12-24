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

## Goals / Non-Goals

**Goals:** a repeated close leaves what a completed close recorded as it was, at the
listing and at the registries; an exact retry of a close the listing already holds
writes nothing; a new close and each publication pass still repair a registry that
missed the close; the first close is unchanged; the proof does not depend on when its
calls fall.

**Non-Goals:** the route's declaration, a seller's reopen in the API-credit storefront,
and any change to convergence, the registry sweep, or listing policy.

## Decisions

The owner directed the change to continue and asked to be brought only the decisions
that need them, relayed by the coordinator. No decision here was put to the owner for
individual approval. The coordinator selected D1 under that standing technical
delegation. D2 to D6 were settled as recommended under it, D2 as amended by the
triage of design review 04, where the coordinator concurred on the exact retry.

### D1 — The API-credit close stays `RERUN`, and the close recognises a repeat

The declaration is right for a storefront where a seller's close is terminal: the
closed state itself recognises the repeat. What fails is the close, which does not
look. Making it recognise a repeat fixes the rewrite for every storefront, repeats
under a new request ID included, and, with what the admission already tells the
handler about an exact retry (D2), meets the declaration's rule.

Rejected:

- **Declaring the close `RECORDED`.** It is a route change this change excludes. Its
  exact retry would answer the first attempt's outcome for the whole retention, after
  the registries were repaired, where a re-run answers what their records say now. A
  repeat under a new request ID would still rewrite the state.
  `kit-owned-storefront-shell` proposes this declaration together with the seller's
  reopen that makes it necessary, and stays free to; the shared close's recognition
  keeps its value then.
- **Doing both.** It takes that decision before the reopen that is its reason exists.
- **Holding the test's time still.** The test would pass over a storefront that breaks
  the requirement.

### D2 — An exact retry of a held close only reads; a new close repairs what is missing

The listing write says whether the listing already held this close (D3). The close
takes one more argument, whether it serves an exact retry, which the API-credit
handler passes from its admission (`Admitted.exact_retry`), as
`marketplace-identity` requires a `RERUN` handler be told.

**An exact retry of a seller's close the listing already held** writes nothing: not the
listing, not a publication record, and no registry is called. It answers from the
records as they are:

| State | The retry answers |
|---|---|
| Publication disabled | `skipped` |
| A configured registry's record is `unpublished` | `closed` |
| No configured registry's record is `unpublished`, or the records cannot be read | `error` |

So a retry after any later write changes nothing, an API-credit resume of the closed
listing included, which republishes it and records `published`: the retry then
answers `error`, the records no longer showing the close.

The requirement asks that a repeat recognised by the state it produced be answered as
a first request would be in the current state. A retry that may not write can answer
only what the records show now. Where none shows the close it answers `error`, though
a new close, sending again, might answer `closed`; it does not guess a send's outcome.

**An exact retry whose listing does not hold the close** is the close's first
application, the first attempt having ended before its local write: it runs as any
close does.

**Any other repeated close** — a seller's close under a new request ID, or a
reconciliation close — leaves the listing as it is and repairs:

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
selects as today, because an `unpublished` record beside a listing that was open may be
the one thing a failed record write left behind, and a close sent once too often there
costs nothing.

The cost: an exact retry no longer repairs. Where the storefront stopped after the
local close and before telling a registry, or a registry missed the close, the next
publication pass repairs a record that disagrees, the sweep a registry with none, or
the seller closes again under a new request ID.

Rejected:

- **An exact retry that resends what a record says was missed.** After a later write,
  an API-credit resume among them, it writes, which `RERUN` does not allow; and no
  record tells an unfinished close from a later write.
- **Amending `marketplace-identity` to admit such a re-run.** It loosens a rule every
  `RERUN` route follows, for one route's repair that publication passes already make.
- **Leaving the registries out of repeat recognition.** A repeat would still rewrite
  `published_at` and could still turn a converged record into a failed one.
- **Sending nothing on any repeat.** A seller would have no immediate way to repair a
  registry that missed the close.

### D3 — The listing write recognises the repeat, and says whether it wrote

`write_listing_update` writes nothing when all of these hold: the status asked for is
`closed`; the listing is stored closed with the reason this write would record, after a
seller's close has kept its own; and no other column is supplied. A supplied
`updated_at` is not another column: it dates a change, and there is none. It returns
`False` only where it recognised such a repeat, and `True` otherwise, a listing the
database does not hold included, for which its `UPDATE` changes no row as today.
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

- `PublicationRuntime.close` decides by it what an exact retry and any other repeat do
  (D2).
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
recorded". The exact-retry requirement in `marketplace-identity` already asks this of a
`RERUN` route and is not changed; the new requirement states what the close does, on
which the declaration rests. Its registry and answer statements govern a close made
through the publication lifecycle with publication enabled; a direct listing write,
such as the VM escrow claim's, sends nothing, as today.

- The listing write's cases, D3's table and a listing the database does not hold, by
  library integration over real SQLite:
  `core/storefront/tests/integration/test_listing_closure.py`.
- D2's selection and answers, by library integration in
  `kit/capacity-publication`, over the real `SQLiteClient` and a
  registry double: two registries with mixed records and with one recorded and one
  not, no record, unreadable records, an exact retry after records turned `published`,
  an exact retry of a close never sent and the convergence pass that repairs it, and
  an exact retry whose listing is still open. The kit has only unit tests
  today, so it gains an integration directory beside them, which its test
  configuration takes in. Its unit doubles give D3's answer.
- The route's exact retry, by application integration through the canonical client:
  `domains/apicredits/storefront/tests/integration/test_exact_retries.py`. Injected
  time moves before the later write and again before the retry. The double-dispatch
  case, the later write a pause, runs with registries disabled, with every registry
  converged, and with a registry unreachable at the retry. A second test resumes the
  closed listing and asserts that the retry changes nothing, calls no registry, and
  answers from the records; a third has a registry miss the close, the exact retry
  leave it, and a new close repair it. The second asserts its answer directly, since
  a new close, which the harness compares with, would send again.

No test sleeps or reads the wall clock to cross a second.

### D5 — Versions move; no compatibility path is owed

`arkhai-core-storefront` takes a minor version, for the answer its listing write gains.
`arkhai-kit-capacity-publication` takes a minor version, since a repository composed
into it must now give that answer, and for its close's exact-retry argument, which
defaults to not a retry. Packages pinning either exactly move the pin and
take a patch version. Read against `marketplace-v0.5.0`: no stored form, message,
route or configuration key changes, so no migration or compatibility path is built. A
listing or record an earlier retry rewrote stays as it is, being valid.

### D6 — Implementation cadence

One round, one session: the listing write, the runtime's selection and answer, their
tests, the API-credit proof, and the version and pin moves. The runtime depends on the
write's answer, and neither is worth a review alone. The API-credit handler's passing
of the retry indication is in the same session.

## Risks / Trade-offs

- **A record that wrongly says `unpublished`.** A repeat trusts it and sends nothing.
  Convergence trusts it too; the registry sweep, which reads the registries
  themselves, closes such a listing on the next pass.
- **An exact retry does not repair.** A registry that missed the close waits for the
  next publication pass or a new close (D2).
- **A seller can no longer force a resend by closing again** once every record says the
  registry took the close. The sweep is the repair for that case.

## Open Questions

None.
