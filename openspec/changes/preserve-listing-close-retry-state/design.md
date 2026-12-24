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
listing and at the registries; it still repairs a registry that missed the close; the
first close is unchanged; the proof does not depend on when its calls fall.

**Non-Goals:** the route's declaration, a seller's reopen in the API-credit storefront,
and any change to convergence, the registry sweep, or listing policy.

## Decisions

The owner directed the change to continue and asked to be brought only the decisions
that need them, relayed by the coordinator. D1 is the recommendation the owner had
before them when they said so. D2 to D6 were settled as recommended under that
direction and were not put to the owner one by one; each names what it follows from.

### D1 — The API-credit close stays `RERUN`, and the shared close recognises a repeat

The declaration is right for a storefront where a seller's close is terminal: the
closed state itself recognises the repeat. What fails is the close, which does not
look. Making it recognise a repeat fixes the cause for every storefront, repeats under
a new request ID included, and keeps an exact retry able to repair a registry that
missed the close.

Rejected:

- **Declaring the close `RECORDED`.** It is a route change this change excludes. A
  close answered `error` because its registries were down would answer `error` to its
  exact retry for the whole retention, after they were repaired, and the retry would
  repair nothing. A repeat under a new request ID would still rewrite the state.
  `kit-owned-storefront-shell` proposes this declaration together with the seller's
  reopen that makes it necessary, and stays free to; the shared close's recognition
  keeps its value then.
- **Doing both.** It takes that decision before the reopen that is its reason exists.
- **Holding the test's time still.** The test would pass over a storefront that breaks
  the requirement.

### D2 — A repeated close sends only what a registry's record says it missed

When the listing write reports that the listing already held this close, the runtime
reads the listing's publication records at the configured registries and:

| Records at the configured registries | The repeat sends to | It answers |
|---|---|---|
| Every one `unpublished` | none; no client is opened and no record written | `closed` |
| Some `unpublished`, others not | the others | `closed`, whatever the others answer |
| None `unpublished` | each registry with a record | by their answers, as a first close does |
| No record, or the records cannot be read | every configured registry, as a first close does | by their answers |

With publication disabled it answers `skipped`, as a first close does.

This is the convergence rule applied to one listing: a closed listing's registry is
sent the close where its record disagrees, and no other registry is
([storefront publication, "Registries converge on each listing's local status"](../../specs/storefront-publication/spec.md#requirement-registries-converge-on-each-listings-local-status)).
Reading only configured registries is convergence's rule too: a record at a URL no
longer configured can never be repaired, and sending to it would rewrite that record
at every repeat.

A repeat that repairs does write: the outcome of the close it resent, which every
publication attempt records. That changes no record of a registry that took the close,
and undoes no later decision, since the listing is still closed. An API-credit resume
of a closed listing leaves records saying `published` against it; a later repeat sends
the close there, as the next publication pass would.

Answering `closed` when a registry already holds the close keeps the answer's meaning.
The first close answers `closed` when one registry of several took it; its repeat,
sent only to the ones that did not, would otherwise answer `error` for the same state.

The narrower selection applies to a repeat alone. A close that changed the listing
selects as today, because an `unpublished` record beside a listing that was open may be
the one thing a failed record write left behind, and a close sent once too often there
costs nothing.

Rejected:

- **Leaving the registries out.** The retry would still rewrite `published_at` and
  could still turn a converged record into a failed one, so the route would still
  break its declaration wherever registries are enabled.
- **Sending nothing on any repeat.** The seller's retry would stop repairing a registry
  that missed the close, leaving it to the next publication pass.
- **Sending as today and discarding a failure.** The registry's own copy is still
  rewritten, and the outcome of an attempt would go unrecorded.

### D3 — The listing write recognises the repeat, and says whether it wrote

`write_listing_update` writes nothing when all of these hold: the status asked for is
`closed`; the listing is stored closed with the reason this write would record, after a
seller's close has kept its own; and no other column is supplied. A supplied
`updated_at` is not another column: it dates a change, and there is none. It returns
whether it wrote, and `update_listing` returns that to its caller.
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

- `PublicationRuntime.close` selects registries by it (D2).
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
recorded". The exact-retry requirement in `marketplace-identity` already asks for this
of a `RERUN` route and is not changed; the new requirement states it of the close, on
which the declaration rests, whatever request ID the repeat carries.

- The listing write's cases, D3's table, by library integration over real SQLite:
  `core/storefront/tests/integration/test_listing_closure.py`.
- The registry selection and answer, D2's table, in the kit's unit tests over its
  repository and registry doubles:
  `kit/capacity-publication/tests/unit/test_registry_convergence.py`.
- The route's exact retry, by application integration through the canonical client:
  `domains/apicredits/storefront/tests/integration/test_exact_retries.py`. Injected
  time moves before the later write and again before the retry; the case runs with
  registries disabled, with every registry converged, and with a registry unreachable
  at the retry. A further test has a registry miss the first close and take the retry's.

No test sleeps or reads the wall clock to cross a second.

### D5 — Versions move; no compatibility path is owed

`arkhai-core-storefront` takes a minor version, for the answer its listing write gains.
`arkhai-kit-capacity-publication` takes a minor version, since a repository composed
into it must now give that answer. Packages pinning either exactly move the pin and
take a patch version. Read against `marketplace-v0.5.0`: no stored form, message,
route or configuration key changes, so no migration or compatibility path is built. A
listing or record an earlier retry rewrote stays as it is, being valid.

### D6 — Implementation cadence

One round, one session: the listing write, the runtime's selection and answer, their
tests, the API-credit proof, and the version and pin moves. The runtime depends on the
write's answer, and neither is worth a review alone.

## Risks / Trade-offs

- **A record that wrongly says `unpublished`.** A repeat trusts it and sends nothing.
  Convergence trusts it too; the registry sweep, which reads the registries
  themselves, closes such a listing on the next pass.
- **A seller can no longer force a resend by closing again** once every record says the
  registry took the close. The sweep is the repair for that case.

## Open Questions

None.
