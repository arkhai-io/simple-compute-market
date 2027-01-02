# Seller lifecycle servicing

`market_deal_servicing` is a storefront-side library. It receives authority
adapters and physical-delivery ports from its domain composition; it neither
interprets financial snapshots nor owns payment accounting.

## Evidence

`SQLiteEvidenceStore(path)` implements the foundation's async evidence port.
`EvidenceSession(connection)` borrows an existing storefront SQLite transaction
so capture and acceptance can commit together; none of these session operations
commits. Call
`capture` from the verified-envelope sink, before returning parsed input, and
`accept` on each acceptance path with the captured buyer message ID and the
accepting seller or administrator principal. Pass lifecycle terms from the
selected Agreement, not current role configuration. They are frozen with the
acceptance so pruning cannot shorten its window.

Evidence IDs reject changed content and retain insertion order. Commitments
have at most one live attempt and superseded attempts cannot become live again.
Replay eviction does not touch these tables. `observe` accepts complete watched
payout/case/recovery observations; unknown payout, open extension, open case or
incomplete physical recovery prevents pruning. With no lifecycle terms or no
adapter pruning keeps evidence indefinitely.

## End service

Register immutable
Agreement timing, commitment and seller identity before delivery. `admit` returns
`retry` on a stale revision and `ended` once a controlling end has arrived; keep
the same session through the corresponding reservation/dispatch/activation or
credential write. An earlier lawful end prevents refused admission from creating
a seller-failure correction. A later clock/authority end does not erase an
already-missed delivery deadline.

`record_end` retains every source and deterministic equal-time attribution. It
atomically journals either the required filing or a pending-classification slot.
`resolve_correction` discharges that slot, records the required filing, or adopts
an explicitly named verified controlling source under the same revision and fixed
basis without rewriting the original request. Both paths preserve the controlling
classification and reuse its filing. A classified selected end suppresses new
filings from later superseded sources. A pending selected site report cannot
discharge an independently established seller failure: its filing is retained in
either arrival order and exposed on seller reads. Later resolution requiring an
unsupported financial revision is visible repair state, never a silent lost filing.
`failure_filing` fixes never-delivered claims at the Agreement start/failure basis
and defers future-start filing until start.
It never computes a monetary remedy. The seller half dispatches these intents.

`EndService.drive_physical` calls an injected domain port with stable operation
keys. That port must adopt dispatched work, never extend leases, and deduplicate
before physical effects. Truncation and termination have distinct keys; late
earlier evidence changes attribution without repeating termination. Recovery
remains the domain's assertion, never inferred from an end intent.

`authorize_delivery` reads the payment adapter before opening a database
transaction, then checks `expected_revision` and admission in a worker thread.
Its optional `apply(session, authorization)` callback performs the protected local
write in that same transaction and must not perform I/O. An adapter allow cannot
override a stale revision or end. It asks the payment adapter for every deal, and
the first allow or refuse journaled for a phase at a revision stands: an answer of
another status at that revision returns `pending`, naming the change, and journals
nothing, so a changed answer only holds the phase back until the revision moves.
`begin_billing` owns the immutable billing key/evidence before I/O. Unknown
results remain pending for same-key adapter resolution and block disclosure;
a validated once-only adapter can return an accepted no-op. Delivery retains
only the returned intent reference.

## Watch

`DealWatch.poll` performs one bounded observation cycle through injected payment
and dispute adapters. Dispute bindings include the Agreement-pinned record key;
the owning adapter verifies signed records before observation. Configure the
client's capture callback to keep exact transport responses as well as projected
signed entries. `WatchSession` retains independent payment/dispute cursors and
last verified views separately from the current read outcome; extensions remain
identified by their own references, not cases. Full-history responses, including
empty ones, cannot regress below the durable cursor. A failed refresh reports its
own outcome while keeping the last verified records available.

Every delivery-end effect is journaled before its record cursor advances. A
counterparty case at a respondent-capable authority is left to `RespondentPoller`,
which signs matching facts or contests them from durable evidence. Its cursor
waits until that exact answer is journaled or the case is confirmed closed.
Authorities without respondent discovery use a stable evidence append, whose items
name the Agreement's seller as their producer. Never-attempted appends to confirmed
closed cases are skipped;
uncertain attempts replay the original key first so an earlier acknowledgement
survives a closed-case race. Payment-stop classification is an injected,
evidence/entitlement-based hook: without it the correction remains pending,
never inferred lawful from event kind. A stop recorded pending is resolved, once,
through `resolve_correction` when a later read finds the hook classifying it; its
recorded end never changes. A complete retention projection can also
be injected with `seller_retention(path, negotiation_id, clock=...)`; a failed
authority read never supplies a new pruning observation. The payment adapter's
optional `AuthorityView.payouts` maps every part to a verified completion observation
or `None`; an absent projection keeps evidence. The observer combines this with
case closes and proven local recovery, preserving first completion observations.
`SellerServicing.prune` refreshes all required records before applying the window.

`peer_hint` preserves evidence and reads authorities, not peer-asserted state.
`watch` yields current views and newly journaled events for one cycle. Compose
its repeated bounded step through `register_deal_watch` in the storefront kit,
which supplies pause, serialization and operator-step semantics rather than a
second timer in this library. Drain physical intents separately through end
service. Domain registration of that step belongs to the domain composition.

## Seller half

`SellerSession.register` records the immutable committed projection beside delivery
registration in the caller's transaction. Supply metadata from the selected
Agreement through its accessors. `SellerServicing` resolves adapters using those
pinned bindings, not the currently offered authorities. Its credential hook checks
the complete authority identity, independently of publication preferences.
For an immutable binding read while ingress owns a write transaction, use
`SellerSession(conn)` on a separate read connection: a session issues no DDL, so
it opens no competing writer.

`list` returns bounded keyset pages from durable watched views. A deal with a
recorded end is `ended` only once its resource is proven released, every payment
part in its watched view has a final stop or an end at or before now, and no case
is open in a saved view of its dispute authority; until then it is `ending`, and
`ending` names each outstanding condition (`release_pending`, `payment_running`,
`case_open`, `case_unobserved` while no view of the dispute authority it names is
saved). `read` refreshes both records and returns physical progress even without
a payment adapter. A
missing dispute credential or unresolved local respondent case marks repair
required, and so does a deal of a mechanism named in `missing_adapters`, the
mechanisms a storefront installs whose configuration composed no adapter: its
reason names the configuration that would, and `unserviceable()` lists every
such deal still open, for the storefront's startup report. `RespondentPoller` lists
one dispute authority's cases under the seller's credential there, its cursor
record derived from the authority alone; it holds nothing beyond its tables and its
inputs, so a servicing cycle builds it afresh. `RespondentPoller.repairs()` exposes
bounded skipped-case diagnostics; temporarily unresolvable local Agreements do not
block later authority-wide cases and retry independently of the listing cursor in a
rotating arrival-order queue, and a resolved case clears its repair under any record.
Cases with no local registered commitment are skipped rather than retained as
repair rows. A payer claim matches only when its buyer request is the selected
end; a superseded surrender receives contesting end evidence. Once-only
commitments remain running until their delivery end, independently of rate-start
events.

`submit` routes explicit financial commands through the payment adapter and cases
through the dispute adapter. A paid-term deal, one whose delivery record carries
a paid term, is returned only by the authority's ruling on its `delivery_end`
filing, so `submit` rejects a `reverse` or `stop` for it. An operator `delivery_end` has no payload or `at`;
it requires an administrator and reason, fixes the local receipt instant, and
atomically records the end and the payee filing before any I/O. Drain
`dispatch_filings` in the controller-owned watch step. It respects deferred starts
and reuses the original key after lost responses. It returns each intent's outcome,
not just the last one. An authority rejection is terminal and retained as repair
required in `read` and `list`, whose `filings` carry the original refusal. Only
pending/unknown attempts are retried, including a semantic owner that must resolve
its original write before another caller can adopt it. A deal's filings are sent in
the order they were journaled, a later one only once every earlier one is accepted
or rejected; until then it is pending, unsent, so an operator's own filing can
answer pending behind an earlier unanswered one. Operator submit returns
only that operation's filing outcome, not unrelated filings' outcomes. Filing
acknowledgement is not a ruling; physical end work never waits for it and sends
no payment stop or reverse.

`interrupt` is the administrator interruption every compute storefront's
interrupt route calls. `interrupt_command` classifies it from the committed
projection: kind `preemption` is the seller's `notice`, refused without the
accepted payee entitlement; kind `failure` is an operator `delivery_end`; a rate
deal must name its kind, a once-only deal defaults to failure, and both need a
reason. Each of those refusals is an `InterruptRefused` raised before any effect.
The administrator and reason are recorded as evidence under the operation's key,
derived from the request by `interrupt_operation_key` when the caller sends none,
so a same-key retry changing either is refused by the evidence store. A failure journals its end before
running the filing and the caller's physical drive side by side. A dry run
classifies and records nothing.

## Servicing cycle

`ServicingCycle` is the one order in which a storefront's servicing loop services
its deals, a page per `cycle()`. The domain contributes only its steps — its named
recovery steps and its site-report correction, which applies its site-report
classifier to one deal's pending site reports in the caller's transaction — and a
`RespondentPort`: `credential_available(authority)` and `dispute_adapter(binding)`.
The cycle takes the seller half, end service, the signer and the clock beside them.

Each cycle first runs respondent discovery once per dispute authority on the page,
whichever deal comes first, building a `RespondentPoller` over an
`AgreementRespondent` adapter and resolving each listed case to its local deal
itself: a case whose Agreement digest differs from the deal's adapter raises into
the poller's repairs. A deal with no authority, or whose authority's credential is
unusable, is left out, and one authority's failure skips no other. Then, for each
deal: the authorities read (committed deals only, dispatching no filing), the
recovery steps, the physical end, local reconciliation, site-report correction,
filing dispatch, and the physical end again. Every step runs in its own error
handler, logged with the domain, the step and the deal. Local reconciliation
admits a missed delivery deadline and, once admission allows, records the deal's
`term-end` final request at the Agreement's end, classified `terms`. Every
registered deal is paged, committed or not, and the position is kept per loop in
`servicing_page_position` once each page is serviced.

## Delivery record read

`read_delivery_record` projects the buyer's `lifecycle_buyer_delivery_read` from
the delivery record and the journaled `delivery_arming` and
`delivery_verification` items alone, never from an authority's outcome. The
lifecycle router serves it to the Agreement's buyer, with the Agreement digest the
route binding states.

## Delivery ingress

`DeliveryIngress.end_delivery` verifies the accepted buyer's market envelope and
rejects any supplied instant. Receipt and final request commit together before
returning an acknowledgement for the route to sign; a retry retains the receipt.
No payment or dispute read is needed, so surrender works during authority outages.
The route owns the seller response signature. Ingress embeds the adapter-owned
claim only when that surrender is selected; an earlier seller-caused end cannot
be pre-empted by a signed payer claim.

`site_report` accepts exact bytes only through an injected domain verifier that
checks the reservation's configured site identity and event binding. The same
method handles push and authenticated pull recovery. Its classification hook
uses verified entitlement evidence; without it, the correction stays pending.
An unentitled classification journals the fixed-basis filing in the end
transaction, including pre-start failure deferred until the Agreement start.
A report correlated to an existing failure adopts its controlling filing, just
as a lawful consequence preserves its lawful classification. Never-delivered
claims use Agreement start, including a pre-start failure recorded late.
Duplicate events preserve their original observation and bytes. Neither ingress
path claims physical recovery or sends financial commands. Source/effect evidence
is pruned only under the Agreement's evidence-retention rule, not a fixed timer.

## Database execution

Constructors do not open databases. Async public operations run bounded database
units in worker threads and never keep a SQLite transaction across authority or
physical I/O. The explicit synchronous sessions and `DeliveryIngress` methods
are composition seams: async callers must use `asyncio.to_thread` (as the lifecycle
handlers do), or an existing database worker.

## Schema

No session or poller creates a table: a storefront composing the library applies
its DDL in migrations of its own chain, so that opening the library's sessions
changes no schema. `SERVICING_SCHEMA` holds the tables and indexes sessions once
created on first use, as `CREATE ... IF NOT EXISTS` DDL, applied by one migration
with `create_schema(connection)` as its body; the statements tolerate tables
already present, since a storefront database built while sessions created these
tables may hold some of them. A table added since is its own set, applied by an
ordinary migration later in the chain that tolerates nothing:
`PAYMENT_OBSERVATIONS_SCHEMA`, the instant of each deal's latest successful
payment observation, with `create_payment_observations(connection)` as its body,
and `PAGE_POSITION_SCHEMA`, each servicing loop's page position, with
`create_page_position(connection)` as its body.

## First use

From a clean repository checkout:

```sh
make dist-ci
make -C kit/deal-servicing test
make -C kit/deal-servicing first-use
make -C kit/deal-servicing typecheck
```

The example uses only public deterministic development identities and the
vendored mediation kit's in-process fixture. It creates its own temporary SQLite
database through the storefront chain's migration bodies (`create_schema`,
`create_payment_observations`), since no session creates a table, verifies and
captures opening/counteroffer/admin acceptance messages, then displays exact-byte
retention, held-money protection, post-window pruning
and restart recovery. It needs no service, credentials, deployment selector or
resident server. It is a library demonstration, not deployed-domain acceptance.

`examples/lifecycle_app.py` is the storefront that three of the examples and the
kit's route tests call: the kit's lifecycle handlers under a real admission core.

`examples/preempt_first_use.py` sends the seller's notice, as both compute
storefronts' `deals preempt` verb does, to signed lifecycle operations backed by
the payments kit's vendored authority and the mediation fixture. Its options are
the shipped spot and on-demand presets under the lane-only servicing declaration
in `examples/preempt.lane.toml`, approved by a default buyer; a charged variant is
refused by a default buyer and approved only through per-term waivers. It shows a
lost notice response read back as a pending stop, its same-key retry, the
on-demand refusal naming `delivery_end`, a changed retry refused, a buyer refused
as administrator, and an earlier payer stop kept as the winner. No rate delivery
is installed. Its JSON is labelled lane-double evidence, never live evidence, with
the installed payments contract's identity and hashes, the in-process target's
mode, the control trace of each funding and lost response the fixture applied, and
each observation's buyer waivers: none for the default buyer, each charged term by
name for the charged variant. Its fixture asset is `USD/6`.
`tests/integration/test_preempt_first_use.py` runs it with the kit's suite;
`tests/integration/test_first_use_examples.py` runs the other examples the
`first-use` target runs that hold a database, and `tests/unit/test_budget_first_use.py`
the budget example.
