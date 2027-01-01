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
compute storefronts' is, or, where none was recorded, as `marketplace-identity`
answers a retry while the lease is held and after it has ended, and runs
nothing; a new close and each publication pass still repair a registry whose record
disagrees, and a new seller's close a registry with no record once none disagrees (D2
gives what they do not reach); an API-credit close that did not reach the listing is
answered as retryable (D7); the first close's registry sends are unchanged; the proof
does not depend on when its calls fall.

**Non-Goals:** a seller's reopen in the API-credit storefront, a timed publication
pass, and any change to convergence, the registry sweep, or listing policy.

## Decisions

The owner directed the change to continue and asked to be brought only the decisions
that need them, relayed by the coordinator. The owner chose D1, in the triage of design
review 08. D2 to D6 were settled as recommended under that standing direction, as
amended by the triages of design reviews 04, 08, 13, 16 and 19. The owner directed D8
after design.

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
A first answer of `error`, a 503 (D7), or a signed 500, is replayed for the retention
although the registries or the database may since have recovered. An attempt that ended without recording an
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
the listing as it is and repairs. Only configured registries' records are read, a
record at a URL no longer configured being one that can never be repaired:

| The configured registries' records | The repeat sends the close to | It records |
|---|---|---|
| any says other than `unpublished` | those registries alone | each outcome, as any close's |
| every record there is says `unpublished`, a registry has none, a seller's close | each registry with none, a probe | a success only |
| the same, a reconciliation close | nothing | — |
| every registry's says `unpublished` | nothing; no client is opened | — |
| no registry has one, or they cannot be read | every registry | a success only |

It answers `closed` where a configured registry's record is `unpublished`, whatever
the others answer it, so that the answer keeps the meaning the first close's had;
otherwise by the answers of those it sends to; `skipped` with publication disabled.
`closed` says that a registry holds the close, not that every one does: a probe that
failed is logged and leaves no record, so no record claims that registry took it.

The probe keeps a repair the released close has. Its selection reaches every
configured registry once no record says other than `unpublished`, so a seller closing
again reaches a registry whose record was lost. Converged registries are not sent to
again for it. A failure at a registry with no readable record is not recorded: it may
never have held the listing, and a `failed` record would be resent by every
publication pass without end
([storefront publication, "Registries converge on each listing's local status"](../../specs/storefront-publication/spec.md#requirement-registries-converge-on-each-listings-local-status)).
It is therefore attempted once for each new close and by nothing else. Recording only
a success also means that unreadable records never turn an `unpublished` one into
`failed`.

The narrower selection applies to a repeat alone. A close that changed the listing
selects and records as today: an `unpublished` record beside an open listing is sent
the close only where no configured registry's record is otherwise, and the registry
sweep is the backstop for one that still holds the listing open.

What repairs a registry that missed the close depends on the records:

| The configured records | A new seller's close reaches it | A publication pass | The sweep |
|---|---|---|---|
| its own disagrees | yes | yes | where the registry holds the listing open |
| none for it, none of the others disagrees | yes, as a probe | no | where it holds it open |
| none for it, another disagrees | not until that one is repaired | no | where it holds it open |
| none at any registry | yes, with every configured registry | no | where it holds it open |
| unreadable | yes, with every configured registry, those that already took the close included | no, while unreadable | where it holds it open |

The API-credit
storefront makes its passes only within capacity reconciliation: when a site poller
first positions itself, when a site's event feed resets, and on each capacity event.
The sweep runs only there too. No deadline bounds that, and a quiet storefront makes no
pass. A new authorized close is the immediate repair of what it reaches above, with the
errors any close has. A timed pass is an unowned gap in the change index.

Rejected:

- **Leaving the registries out of repeat recognition.** A repeat would still rewrite
  `published_at` and could still turn a converged record into a failed one.
- **Sending nothing on any repeat, or nothing to a registry with no record.** A seller
  would lose an immediate repair the released close has.
- **Probing in the same close as the disagreeing registries.** As bounded, and it
  would reach an unrecorded registry while another stays down; the released close does
  not reach it then either, and the sweep covers it.
- **Recording a probe's failure.** Every pass would resend it, to a registry that may
  never have held the listing.
- **A first close that also sends to every registry holding a record.** It changes a
  first close, which this change leaves alone.
- **A timed publication pass for the API-credit storefront, here.** A new loop with
  its own controls, more than this repair needs.

#### 55 F1 — A repeat never writes over a recorded success

Two repeats can overlap: both read a record that says `failed` and both send. If one
succeeds and records `unpublished`, the other's later failure must not replace it. So a
repeat writes a registry's outcome only where the record does not say `unpublished` at
the moment of writing. The publication write tests this in the statement that writes, so
no other writer comes between the test and the write, and it takes the condition as an
option that the repeat alone uses. A repeat never selects a registry whose record it read
as `unpublished`, so it loses nothing it should record. Its answer still comes from the
records it read and the replies it got.

A first close and a publication pass write as before. A late failure from either, and a
close overlapping a reopen, can still replace a newer record; that is the released
behaviour, and an unowned gap in the change index.

Rejected:

- **The same condition on every failed close.** Where a record wrongly says `unpublished`
  beside an open listing, a failed first close would go unrecorded, and it changes what a
  publication pass records.
- **Comparing with everything the repeat observed, or a lock for each listing held across
  the sends.** The first is more than the promise needs. The second holds coordination
  across network calls and does nothing between processes.
- **Promising only for closes that do not overlap.** It leaves a record known to be wrong.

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
  `core/storefront/tests/integration/test_listing_closure.py`. D7's commit phase is proven
  there too, over the real `SQLiteClient` and real database locks: another connection's
  write lock fails the write before its commit, raised as `ListingWriteNotCommitted`, and
  another connection's open read, under the rollback journal these databases use, fails
  the commit itself, raised as a plain `sqlite3.OperationalError`. The client opens the
  listing write's connection through one private method, which these tests override to
  connect with no busy timeout, so none waits out a lock.
- D2's selection and answers, by library integration in `kit/capacity-publication`,
  over the real `SQLiteClient` and a registry double: two registries with mixed records;
  one `unpublished` and one with no record, where a seller's repeat probes it, a failed
  probe writes no record and a reconciliation repeat sends nothing; a disagreeing record
  beside a missing one, where nothing is probed; no record and unreadable records, where
  a failure writes none; a repeat after the records turned `published`; a local read or
  write that fails, which calls no registry; an operational error before the write's
  commit, raised as D7's type from the kit close's binding check, through a hooks double,
  and from the listing write; and the convergence pass that repairs a missed close. The
  kit has only unit tests today, so it gains an integration directory beside them,
  which its test configuration takes in. Its unit doubles answer every listing
  write `True` and hold no repeat rule of their own.
- A repeat's late failure after another close's recorded success (D2, 55 F1), by library
  integration in `kit/capacity-publication`: the registry double holds one reply until the
  other repeat has recorded its success, then fails it. The record stays `unpublished` and
  the registry is not listed as diverged. No sleep or scheduler timing orders the two.
- The route, by application integration through the canonical client:
  `domains/apicredits/storefront/tests/integration/test_exact_retries.py`. The close
  leaves the double-dispatch cases, which prove `RERUN` routes. Injected time moves
  before the later write and again before the retry. With a registry converged and with
  one unreachable at the first close, after a pause and after a resume, the exact retry
  answers the first response, changes nothing and calls no registry; a new close
  repairs the registry that missed it.
- The route's failure answers, in the same module. A real fault shows the composed close
  answering 503: after startup the listing's binding table is renamed, so the domain's
  binding read fails and the replay table is untouched. The answers by failure type come
  from the close collaborator below, supplied to raise `ListingWriteNotCommitted` (503),
  a plain `sqlite3.OperationalError` (as a commit failure raises) and an error of another
  kind (each the signed 500 with the fixed detail, carrying none of the error's text).
  Each answer is replayed by the exact retry, which does not call the collaborator again.
  A lock on the database is not used here: it would refuse the replay reservation first.
- That collaborator is the one further seam: `ListingService` takes the publication close
  it calls through its constructor, and `ApiCreditCompositionSeams` supplies it,
  defaulting to `close_order`.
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

A `RECORDED` request never dispatches over a row that was not admitted as `RECORDED`.
This is the guard's permanent behaviour for any route whose declaration changes, not a
compatibility path for one release's rows, so it has no retirement and no
release-handbook row. It is what `marketplace-identity`'s "A `RECORDED` request MUST
NOT be dispatched more than once" already asks.

The case that needs it now: `marketplace-v0.5.0` admitted the API-credit close as
`RERUN`. Such a row records no outcome, so what its attempt did is not known. It is
kept to its origin plus twice the skew, or its lease's end if later — ten minutes from
the request's first signing at the default 300-second skew, not the 24-hour retention:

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
migration is built. The store's schema and each row's expiry are unchanged, and no
other resolution's retry changes. The guard's module docstring and the admission table
in `tools/request-replay/README.md`, the component's interface, describe the rule.

`arkhai-core-storefront` takes a minor version, for the answer its listing write gains
and the failure type it names, and the API-credit storefront, which imports that type,
raises its floor to that minor (`>=0.23.0`, from today's 0.22.0).
`arkhai-kit-capacity-publication` takes a minor version, since a repository composed
into it must now give that answer. `arkhai-apicredits-storefront` takes a minor
version, since how its close answers an exact retry changes. `arkhai-request-replay`
takes a patch version, and the API-credit storefront raises its floor to it, so it
cannot compose with a guard that would dispatch the row. That floor is a runtime
dependency (`>=0.1.1`): today the storefront names the package for its tests alone and
reaches the guard through `arkhai-kit-authenticated-requests`, whose own floor stays, and
a development dependency constrains no installed storefront. Packages pinning either of
the first two exactly move the pin and take a patch version, unless they already take
more; the VM storefront also pins the bare-metal storefront exactly, and moves that pin
with it.

Rejected:

- **Leaving the row to be reclaimed once more.** The guard then records an outcome on a
  `RERUN` row, and every later retry is told the request is in progress.
- **Promoting the row to `RECORDED` through one final attempt.** It dispatches a request
  again, and needs a store step that rewrites a row's resolution.

### D6 — Implementation cadence

One round, one session: the listing write, the runtime's selection and answer, the
route's declaration, the replay guard's rule for a retained row, their tests, the
composition seams, the route's 503 answer and removed catch-all (D7), and the version and pin moves.
The runtime depends on the write's answer, and neither is worth a review alone.

### D7 — A close that did not reach the listing is answered as retryable

The API-credit route answers 503 with

```json
{"detail": {"error": "listing_close_incomplete",
            "hint": "This attempt did not close the listing. Send the close again as a new request, under a new request ID."}}
```

where an operational database error is proven to precede the local close's commit: in
a read of the listing's binding, or in the listing write before it issues its commit.
No registry has been told. It is the compute storefronts' status and error code, with
a hint that fits a recorded answer: the 503 is the request's outcome, so an exact retry
replays it, possibly after later writes, and the hint therefore speaks of the attempt
and never says the listing is unchanged.

A failure the publication lifecycle handles during fan-out, a registry client that cannot
be opened among them, is not the route's to raise: the close answers from what the
lifecycle knows, `error` where no registry took it and none is recorded as having taken
it (D2). That answer is recorded and replayed like any result and carries none of the
failure's text, and a later pass or a new close repairs the registry.

A failure that does reach the route, at the commit or after it, is not proven: its effect
is unknown, and the seller reads the listing before sending a new request. So is a failure
of any other kind. The route's catch-all, which answers with the error's text, is removed
from this route alone, so the admission core answers these with its signed 500 and fixed
detail, logs the error, and records that answer
([marketplace identity, the signed-response requirement](../../specs/marketplace-identity/spec.md)).
The route's existing 400 for a `ValueError` refusal is unchanged. A database that cannot
take the replay reservation is answered earlier, 503 `admission_unavailable`, as today.

The route cannot tell where an `sqlite3.OperationalError` arose, so the close says so: an
operational error proven to precede the commit reaches the route as
`ListingWriteNotCommitted`, a subclass of `sqlite3.OperationalError` that
`core/storefront` defines. The route catches that type alone. It is raised at three call
sites and no other:

| Call site | What is wrapped |
|---|---|
| `close_order`, `apicredits_storefront/services/publication_service.py` | its `binding_for_listing` read |
| `PublicationRuntime.close`, `kit/capacity-publication` | its call to `_require_persisted_binding`; the helper, which publish and reopen also call, is unchanged |
| `SQLiteClient.update_listing`, `core/storefront` | for a write asking `closed`, everything before `commit`; the commit itself is outside, and other writes raise as today |

The compute storefronts' broader catch and `reconcile` still catch the subclass and are
not changed.

Rejected:

- **Catching every `sqlite3.OperationalError`, as the compute routes do.** It would
  claim a failure at the commit left the listing as it was.
- **Leaving it to `kit-owned-storefront-shell`.** Until then a locked database would be
  a recorded 500 carrying the error's text, replayed while the listing stayed open.

### D8 — The provisioning image installs its Ansible collections from committed archives

The owner directed this on 2026-12-28, after design. The pipeline evidence every
validation requires builds the provisioning image, whose build downloads four
collections from Ansible Galaxy. Galaxy answered 503 for one for hours, so three of the
pipeline's four jobs stopped before any scenario ran. `dev` has since removed the
download (pull request 493, `1d03accdb`). This change takes that part of it ahead of the
full merge of `dev`, which the workflow makes only after the open round's triage. No
design review has read this decision; the implementation review of its section reads it
as new.

The part is taken exactly as `dev` holds it, so the later merge meets identical text:

| Taken | How |
|---|---|
| `provisioning/compute/service/collections/`: the four archives and their README | whole |
| `provisioning/compute/service/Dockerfile.dockerignore`, its two entries admitting the archives | whole |
| `provisioning/compute/service/tests/unit/test_image_collections.py` | whole |
| `reviewed-binaries.toml` in `scripts/`, `scripts/check_public_content.py` and `scripts/tests/test_check_public_content.py`: without them the public-content check refuses the archives | whole |
| `.gitattributes`, its `*.tar.gz` line | whole |
| `provisioning/compute/service/Dockerfile` | the offline install in place of the download, with the comments on it |
| `AGENTS.md`, `docs/guidance/repository/images.md`, `openspec/specs/market-change-workflow/README.md` | the exception row, the bullet and the paragraph that describe the archives and the list |

The versions stay the ones the image installs today, and the SHA-256 of each archive is
the one `dev`'s list records as reviewed. The rest of pull request 493 — the check of
environment reads, the retired operator stacks, the configuration, charts and versions —
comes with the full merge. The Dockerfile therefore keeps its `ANSIBLE_ROLES_PATH` and
`ANSIBLE_COLLECTIONS_PATH`, which this branch's service and
`provisioning/compute/iac/tests/test_relay_assets.py` still rely on, and does not take
the comment saying that nothing names the collections path.

An isolated trial of the archives with this branch's Dockerfile passed the four tests of
`test_image_collections.py` and installed all four collections with `--offline`. Its
script then exited 1 on its own last count: it expected four `MANIFEST.json` files, and
`community.general` holds a fifth among its test fixtures. The trial built no image, so it
stands in for no evidence.

Nothing about the close changes. No evidence kind, review or test is waived: earlier
results stay as recorded, and the new commit is validated and reviewed afresh. The work
is one round of one session, beside D6's.

Rejected:

- **Waiting for Galaxy.** Its recovery has no known time, and the next outage would stop
  the pipeline again.
- **Merging all of `dev` now.** The workflow refuses it while a round is untriaged. It is
  still owed after triage.
- **Taking all of pull request 493 here.** Most of it is unrelated to the outage, and it
  would be reviewed twice.

## Risks / Trade-offs

- **A record that wrongly says `unpublished`.** A repeat trusts it and sends nothing.
  Convergence trusts it too; the registry sweep, which reads the registries
  themselves, closes such a listing on a later pass.
- **A missed close can stay advertised.** On the API-credit storefront, until a
  capacity event, a feed reset, a restart or, where it reaches the registry, a new
  close. A registry with no record beside a disagreeing one waits for that repair or
  the sweep (D2).
- **A registry that never held a listing is probed again** by each new close of it
  while others are converged: one send for each seller request, and no record.
- **A retry across the upgrade learns nothing.** It is told the outcome is unknown, and
  the seller reads the listing (D5).
- **A replayed answer can be stale.** An exact retry repeats a first `error` after the
  registry has been repaired; reading the listing or a new close tells the present
  state (D1).
- **A seller can no longer force a resend by closing again** once every record says the
  registry took the close. The sweep is the repair for that case.

## Open Questions

None.
