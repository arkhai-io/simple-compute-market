# Deal Lifecycle Architecture

## Commitment and authority

Discovery, negotiation and the selected mechanism's commitment act are protocol.
After commitment, peer exchanges and fulfillment are lifecycle: a refusal to
continue leaves evidence of an obligation, not an incomplete negotiation.
The negotiated Agreement is input to the mechanism's committed form. Hosted
payments commits a mandate bound to the JCS hash of that Agreement; Alkahest
commits arbiter and DemandData. The buyer derives and checks the form before
committing. No universal cross-mechanism agreement digest exists.

Settle is the post-commitment hand-off to the seller, not another protocol step.
Information known and binding before agreement belongs in the Agreement; secrets
and personal delivery information are exchanged after commitment. Later
information is evidence, kept by each party rather than committed by core:
authority-created facts stay in authority records, and fulfillment-created facts
in delivery results.

A deal's dispute authority is independent of its payment authority. The accepted
option pins interface, origin, account, record key and interface-owned params.
Configuration selects new offers, not authorities for running deals. Full identity
matching prevents a real account from being paired with an attacker-controlled
origin or signer. Registry recommendations are operator-authored discovery data;
buyers opt in explicitly, while local full-identity preferences and vetoes prevail.
Credentials bind separately by that identity, so preference changes cannot redirect
servicing. Missing accepted-authority credentials are visible repair state.

## Parts and terms

An option separates commercial `price`, schema-tagged mechanism `settlement` and
codec-owned `lifecycle`. Canonical option identity includes all present groups;
selection mirrors the schema with buyer-owned parameters. Common lifecycle query
projections match the same option and asset as the price predicate: missing
notice/deadline remains missing, absent entitlement is false and absent penalty
is integer zero. The Agreement's start and duration define the absolute horizon;
there is no second maximum term in an option.

Payment adapters translate deal commands into per-part operations at the
mechanism's actual joints. Hosted once parts have no start or stop. Their
prepaid-service end is the Agreement term end; setup encodes Agreement start,
effectively clamped to approval by the payment service. Holds derive from the
part's own end plus the agreed dispute window, independently of approval expiry.
Only the accepted dispute authority receives extend/lift permission and its cap
is carried into every part (null means unbounded). Party stop entries derive only
from entitlements; notice and partial-period treatment cannot be waived locally.
The codec maps started_period/last_boundary/stop to charged/returned/prorated,
which the payment authority prices; the payments transaction adapter composes rate
behaviour in only for a mandate with a rate part.

The dispute authority advertises its minimum window as a nonnegative safe integer;
the consumer does not substitute a fixed duration for that policy. Compute terms
cover the delivery deadline plus the advertised minimum, and the payment hold
uses that complete accepted window. A shorter advertised minimum does not shorten
the delivery allowance, relax the buyer's timing checks or change the authority
and terms pinned by an existing Agreement.

Premature-stop penalty is a canonical nonnegative decimal string in the option's
asset minor units, absent/zero meaning none. A bond is reserved seller stake
beyond reversible held payment, not another name for that penalty. Hosted
builders refuse bonds. Alkahest releases whole escrows or declares a split; it
has no lifecycle adapter and emits no lifecycle terms. Its release-model options
are recipient, oracle_gated or interruptible where the domain supports them.

**The class never enters an end.** A compute option's class — reserved, on-demand,
spot or committed spot — is read from its early-termination entitlements and says who
may end a lease early, never what has been paid for. No end rule reads it: a deal's
delivery ends at the instant its mechanism reports it funded through, however it is
billed, so a reserved or committed-spot deal billed in parts ends at its funded instant
like any other, and what a buyer owes for leaving a committed term that way is no part
of the rule.

## Package and counterpart boundaries

| Package | Responsibility |
|---|---|
| `kit/deal-lifecycle-contracts` | Commands/outcomes, per-part payment and per-agreement dispute events, peer messages, routes and evidence carriers |
| `kit/deal-lifecycle` | Terms, adapter protocols/tables, evidence interface, neutral response acknowledgement binding/verifier |
| `kit/deal-lifecycle-client` | Typed signed storefront lifecycle transport |
| `kit/deal-lifecycle-buyer` | Buyer dispatch, file-backed evidence, end retry plans, prune/export; client and Agreement projection injected by the domain |
| `kit/deal-servicing` | Seller dispatch/read/list, the servicing cycle's step order and page position, observation cursors, end/admission journal, the terminal-settlement step, evidence/retention and respondent discovery and answers |
| `kit/arkhai-payments` | Stateless payment adapter composing once and rate parts, published resources/models/vectors and shared clock-injected fixture engine |
| `kit/arkhai-mediation` | Stateless dispute adapter/client, claim framing/signing, published resources/models/vectors and contract fixtures |
| `kit/alkahest` (`market_alkahest.payment_adapter`) | Once-only payment adapter for `alkahest.v1`: no financial action after the composition's commitment validator accepts the selected stage's evidence |

Current Alkahest authorizes delivery through `AlkahestOnceAdapter`, which composes
`OnceDeliveryPolicy` as `kit/arkhai-payments`' adapter does. It refuses evidence
naming another deal or commitment before the injected validator runs, supports no
payment command, so `submit_payment` refuses every one, makes billing start a
no-op only with activation evidence, and answers a read as rejected naming
`alkahest.v1`, so a lifecycle read of an Alkahest deal shows delivery with no
payment account. Each compute storefront supplies its own validator, since its
commitment differs: VM's is the escrow reference, bare metal's the Agreement
digest. The adapter sits in the mechanism kit, not the compute delivery library,
which knows no mechanism. A missing table entry still never implies allow, and an
Alkahest deal's `delivery_end` filing stays unsupported.

**Terminal settlement reaches end service through one step.** An Alkahest escrow's
state lives only in the settlement worker's repository (`kit/settlement-runtime`), so
the worker's terminal report is Alkahest's own report of its end, and no lifecycle read
stands in for it. Both compute storefronts wire the worker's terminal callback to one
`kit/deal-servicing` step, `TerminalSettlement` (`market_deal_servicing.terminal_settlement`),
composed with the compute family's `classify_terminal_settlement`
(`arkhai_compute.end_classification`), their physical end and their clock, as
`DealWatch` is composed with `classify_payment_stop`, so the kit names neither the
settlement runtime nor a domain, and no other route ends delivery on a terminal
outcome. The step reads the worker's record through a protocol of four fields —
`obligation_ref`, `agreement_ref`, `collection_state` and `reclaim_state` — and decides
from the record before the outcome reported, since the worker reports a succeeded
collection as a generic `terminal` carrying whatever mechanism status the record holds:
a succeeded collection is `collected`, a succeeded reclaim `reclaimed`, and only
otherwise is the reported outcome read. How each outcome is classified is
"A terminal settlement outcome is classified as a `terms` stop" in
[One end instant, transactional admission](#one-end-instant-transactional-admission).
Each storefront keeps only its worker's wiring: VM's step registers a deal's delivery in
the recording transaction (`prepare`), since a VM deal may settle before its delivery
is registered, and bare metal registers at acceptance.

Mechanism and dispute kits depend on foundation/contracts, not either role's
orchestration. A dispute kit names one interface, never a payment mechanism;
compatibility arrives as authority advertisement data. Domain roots inject both
adapter families. Core buyer binds no lifecycle kit. Storefront loops are hosted
by the shared loop controller; the site has no payment dependency or credential.

| Actor/action | Counterpart whose answer is reported |
|---|---|
| Buyer negotiate, commit, hint, end_delivery | Storefront |
| Buyer approve or an entitled payment command | Payment authority |
| Either party file, append, read cases | Agreement's dispute authority |
| Seller voluntary reverse and supported entitled payment commands | Payment authority |
| Seller end physical delivery | Its own storefront/end service |
| Dispute authority extend, lift and remedy effects | Payment authority, outside SCM |

Each authority is trusted for its own records, never inferred from a peer's hint
([`adversarial-design.md`, "An authority speaks for its own records and nothing else"](../../../docs/guidance/engineering/adversarial-design.md#an-authority-speaks-for-its-own-records-and-nothing-else)).
The buyer's protection is its own action at an authority and the evidence and
case it keeps, not the counterparty's cooperation or an assumption that the
seller runs SCM
([`adversarial-design.md`, "No party's protection depends on its counterparty"](../../../docs/guidance/engineering/adversarial-design.md#no-partys-protection-depends-on-its-counterparty)).
Signed claim formats and a commitment each mechanism defines keep other dispute
authorities possible.

Commands have stable operation keys and accepted/rejected/pending/unknown outcomes.
Unknown is not failure or success: read and same-key retry resolve it
([`adversarial-design.md`, "An unknown outcome is neither success nor failure"](../../../docs/guidance/engineering/adversarial-design.md#an-unknown-outcome-is-neither-success-nor-failure)). Payment and
dispute records have separate sequence/cursor domains; no global order is inferred
([`adversarial-design.md`, "One authority's sequence orders its own decisions"](../../../docs/guidance/engineering/adversarial-design.md#one-authoritys-sequence-orders-its-own-decisions)).
Exact signed records are retained separately from each refresh's current outcome
([`adversarial-design.md`, "Evidence is kept as the exact bytes received, apart from current state"](../../../docs/guidance/engineering/adversarial-design.md#evidence-is-kept-as-the-exact-bytes-received-apart-from-current-state)).
Snapshot verification checks mode, deal/mandate/receipt binding, identity validity
windows and the durable minimum sequence before state consumption. A failed refresh
does not turn an old verified view into current successful observation.

**The kit owns each deal's servicing order.** Each compute storefront's
`deal-servicing` loop runs `ServicingCycle.cycle` (`market_deal_servicing.servicing`),
which services one page of deals per cycle in one order. It first drives the physical
end of every deal on the page, each deal in its own error handler, so a failed
teardown skips no other deal's. An end recorded before the cycle — a site's pushed
report, a buyer's `end_delivery`, an administrator's interruption, a teardown that
failed — so waits behind no authority read, which can take an authority client's whole
timeout, and behind no earlier deal's steps. A deal with no pending end costs that pass
one local transaction, since the physical end calls the site only for a pending
`terminate` or `truncate` intent. It then runs respondent
discovery once per dispute authority on the page, since the respondent listing is
scoped by the authority's one credential: a `RespondentPoller` built per cycle over its
durable cursor, whose record is derived from the authority's identity alone. A deal
with no dispute authority, or whose authority's credential is unusable, is left out,
its credential repair already showing it. The kit's one `resolve` maps a listed case to
its local deal and dispute adapter by commitment; a case naming no local deal is
skipped, and one whose Agreement digest differs from the local deal's raises, so it
stays a respondent repair naming the mismatch. Then, for each deal in order: the
authorities read, the domain's recovery steps, the physical end, local reconciliation,
site-report correction, filing dispatch and the physical end again. The deal's own
steps drive its physical end twice because its authorities read and recovery, and then
its reconciliation, correction and filing, can each record an end the drive before them
could not see; an end a deal's own steps discover is torn down within those steps,
before the next deal's.
Every step, each authority's discovery included, runs in its own error handler and is
logged naming the domain, the step and the deal or authority, so a failed step skips
nothing after it. A domain contributes only its steps — its site-report recovery and
its site-report correction, which applies the compute family's site classifier — and
a respondent port of two operations, `credential_available(authority)` and
`dispute_adapter(binding)`, with its signer and clock beside them.

Every registered deal is paged, committed or not, so an uncommitted surrender still
gets its physical end; the payment and dispute authorities are read only for a
committed deal, and filings are sent only in the filing step. Local reconciliation
admits a missed delivery deadline and then, once admission is not awaiting a payment
observation and the Agreement's end has passed, records the deal's own term-end final
request at that end, classified `terms`, in both domains; a payment authority's own
stop at the same instant sorts before it by source. It also ends a payments deal whose
funded instant no verified read confirms once its pool's bound has passed, and resolves
such an end once a verified read decides it ("A funded instant no read confirms ends at
its pool's bound" in
[One end instant, transactional admission](#one-end-instant-transactional-admission)).
Running after the deal's authorities are read, it decides on the view that read saved,
or, the read having failed, on the last one saved, and the deal's own second physical
end tears down what it records. A domain composes into the cycle a pool-bound reader,
`(site_id, pool_id)` to a number, none or unavailable, for a deal whose bound could not
be read at registration. The cycle keeps its page position
in the kit-owned `servicing_page_position` table (`market_deal_servicing.schema`), one
row per loop, saved once a page is serviced, so a restarted storefront resumes from it
and one stopped mid-page services that page again.

## One end instant, transactional admission

End service retains every final request: stable source identity, actor, cause,
instant, evidence and controlling source, including equal-time/superseded requests.
The earliest instant among the requests that echo no other wins; stable identity orders ties (buyer-surrender/payment-stop
sources sort before site-event echoes)
([`adversarial-design.md`, "Ties are broken by a stated rule"](../../../docs/guidance/engineering/adversarial-design.md#ties-are-broken-by-a-stated-rule)). There is one delivery end, not separate
local financial and physical end decisions. Ruling attribution uses the pinned
dispute-record signer; payment account-to-principal mapping is injected from
accepted identities and never inferred from account syntax.

Caller-session revision/CAS admission orders reserve, dispatch, activation/start
and disclosure against end recording. A stale admission retries without effects.
Authority I/O runs outside write transactions; a bounded local apply callback may
share admission's transaction. Async database units run on workers, including
negotiation capture and report ingress; borrowed-session methods remain synchronous
for their transaction owner. Constructors do not initialize databases.

![A payer's stop before disclosure: the local end refuses the disclosure](diagrams/rate-deal-stop-before-disclosure.svg)

This companion's rate-deal sequence diagrams draw the buyer client, end service, the
site, the payment authority and the dispute authority as lifelines. Numbered arrows
give the order, an arrow to its own lifeline is a local transition, and end service's
steps are marked P for its physical work and F for its authority work, the filings and
the records of rulings. A diagram draws the system's order, not a run: one may combine
on a single deal steps the lanes prove on separate deals.

`record_end` atomically keeps the request and required filing or pending
classification slot. Classified lawful ends include verified entitled stops,
terms, rulings and surrender. Seller failures include unentitled withdrawal and
established non-delivery. Ambiguity remains pending without delaying physical work.
The compute-family pure classifier correlates retained physical command identities;
a site echo adopts its controller's classification/filing rather than creating a
second fault. `resolve_correction` validates and adopts that controller in the same
journal, recording it on the stored request as its controlling end in the same
transaction as the classification and changing nothing else of the request: its source
identity, instant, actor, cause, source and evidence stay as received. A repeated
resolution naming the same controller is admitted unchanged, and one naming another is
refused. A later source is only evidence
once the selected end is classified; a pending selected report cannot discharge an
independently established seller failure's filing.

**An echo is never the deal's end.** The deal's end is the earliest request that
echoes no other: `EndSession.selected_end` (`kit/deal-servicing`'s `journal.py`) skips
every request naming a controlling end, whatever its instant, and the lifecycle read,
the delivery path's end hand-off and admission all read the end through it. A
controlling end precedes the report it controls, which `_validate_controlling`
enforces, with one exception: the journal's own missed delivery deadline may control
a site report naming an earlier instant. A site report's instant is on the site's
clock and the storefront's ends on its own, and the journal orders them by those
numbers together, so a site clock behind the storefront's by more than the gap
between approval and commit names an earlier instant for an activation lapse the
storefront's missed deadline preceded in real time. The report still echoes that
failure, so the echo neither moves the end nor files again. No other echo precedes
its controlling end; where one shares its controlling end's instant and its source
identity sorts first, as a site's release-failure report beside its lapse report
does, the rule moves only the attribution to the controlling end, never the end's
instant. Leaving such a report pending instead would make an unclassified report
the deal's end at the site's instant, since the journal selects the earliest
request.

**One compute-family classifier for every payment stop.** `classify_payment_stop`
(`arkhai_compute.end_classification`), beside the site classifier and `payment_actor`,
classifies every verified payment final stop the watch records, once-only deals'
included. Both storefronts' watch factories pass it through
`DealWatch(classify_payment_end=...)`, bound to the deal's accepted entitlements and the
Agreement's end, its start plus its duration in whole seconds:

| Cause | Classification |
|---|---|
| `payer` or `payee` | `entitled_stop` when the accepted entitlements name that party, else pending |
| `authority` | `ruling` |
| `terms` | `terms` when effective at or after the Agreement's end, `exhaustion` before it |
| anything else | pending |

The payment authority records funds running out and the term end under the one cause
`terms`, so the stop's effective instant tells them apart; the recorded cause stays the
authority's. When the watch reads a stop it recorded earlier with its classification
pending, and the classifier classifies it on that read, it keeps the recorded end and
resolves only the pending slot, once, through `EndSession.resolve_correction`. Each
compute buyer passes the same classifier to the buyer half for its own read.

**A terminal settlement outcome is classified as a `terms` stop.** A verified answer
from the mechanism that an escrow can no longer pay the seller says nothing of why, as a
`terms` stop does not, so `classify_terminal_settlement` classifies it through
`classify_payment_stop` as one, at the instant the storefront observes it:

| Outcome | Ends delivery | Classification |
|---|---|---|
| `expired`, `reclaimed`, `failed` | Yes, at the instant the storefront observes it | `terms` at or after the Agreement's end, `exhaustion` before it |
| `collected`, `manual_required` | No | — |
| anything else | No; the step logs a diagnosed refusal | — |

`expired` and `reclaimed` arrive at or after the Agreement's end, since an escrow expires
at it and a reclaim requires expiry, so they end nothing the term end does not; a
`failed` before it is exhaustion. The end is recorded once per obligation, with source
identity `settlement-terminal:<obligation>`, source `settlement` and cause
`settlement_<outcome>`, so a plan of several obligations keeps each and the earliest
governs. `manual_required` ends nothing: the worker cannot tell, and an answer that says
nothing of the escrow ends nothing; the obligation waits for an operator, who ends the
lease at the site where it must. A record naming no obligation or no Agreement, an
outcome outside the five, and an Agreement with no delivery record end nothing and are
logged, never raised, since the obligation is terminal for the worker and nothing on
its record would change between retries. A terminal-settlement end a marketplace 0.4.0
VM storefront recorded with its classification pending stays as recorded: its cause is
the worker's error text, not the outcome, so no verified evidence resolves it.

Non-delivery is established at the earlier of term end and the accepted delivery
deadline after max(commitment, Agreement start), without durable timely available
evidence. Site activation is not buyer delivery. Never-delivered correction fixes
Agreement start as its basis: journal now, wait until start if future, and never
future-date or recompute a filing. A later lawful stop cannot erase prior failure
([`adversarial-design.md`, "A recorded fact is not undone by a later one"](../../../docs/guidance/engineering/adversarial-design.md#a-recorded-fact-is-not-undone-by-a-later-one)).
A seller exceptional end journals a cause=payee case and sends no stop/reverse for
that remedy. Physical teardown does not wait for filing, classification or ruling
([`adversarial-design.md`, "Work a party can do alone does not wait for others"](../../../docs/guidance/engineering/adversarial-design.md#work-a-party-can-do-alone-does-not-wait-for-others)),
nor for an authority read: each servicing cycle drives the physical end of every deal
on its page before it reads any authority, and an end a deal's own steps record is torn
down within them ("The kit owns each deal's servicing order" in
[Package and counterpart boundaries](#package-and-counterpart-boundaries)).

Due ends terminate now; future ends truncate at second precision or finer.
Before dispatch, release only behind the site's guard; in-flight create is adopted
then terminated. Queued teardown is never reported as released. Billing-start
intent/key/evidence belongs to end service; delivery retains its reference. A
once-only deal's billing start is a validated no-op.

**A changed authorization answer holds a phase back.** `EndService.authorize_delivery`
asks the deal's payment adapter for every phase of every deal, whatever its parts; a
servicing declaration enables rate offers and does not decide their delivery. End
service journals one authorization answer per phase and admission revision, and the
first `allow` or `refuse` journaled for a phase at a revision stands for that revision;
a `pending` answer is journaled without completing, so it stands for nothing. A
once-only adapter's answer depends only on stored evidence, but a rate adapter reads a
fresh signed snapshot each time, so its answer can change while the revision stands
still: an `allow` turns `pending` while the payment authority is slow or unreachable or
its snapshot is stale, or turns `refuse` once the authority shows a stop the watch has
not yet recorded. When the adapter later answers a phase differently at the same
revision, end service returns `pending`, its reason naming the journaled answer and the
changed one, and journals nothing; the delivery path drives a pending phase again later.
Answers are compared by status alone, since a fresh read's evidence references differ
every time. A changed answer can therefore only hold a phase back, never advance one, as
financial evidence only narrows admission
([`adversarial-design.md`, "Pending never allows, and later evidence only narrows"](../../../docs/guidance/engineering/adversarial-design.md#pending-never-allows-and-later-evidence-only-narrows)). The watch's record of an end moves the
revision, and admission then answers `ended`; an end already due by now is admission's
own refusal and is returned as it is, not as a changed answer. Teardown follows the end
the watch records, never an authorization.

**The deadline barrier.** An undelivered rate deal waits until the deadline rule above
classifies non-delivery and files `delivery_end(cause=payee, delivered=false)`, which
returns a priced setup part. A rate buyer ends at the payment authority, and its hint
is a courtesy lost while the storefront is down, so end service learns of the stop
only when the payment watch
records the authority's final stop. For a deal that is not once-only, admission's
missed-deadline branch therefore acts only on a successful payment observation made
at or after the deadline that shows no lawful end effective at or before it
([`adversarial-design.md`, "A decision's outcome is learned from its authority, after its deadline"](../../../docs/guidance/engineering/adversarial-design.md#a-decisions-outcome-is-learned-from-its-authority-after-its-deadline)). Until
one is made admission answers `awaiting_observation` at the unchanged revision; end
service keeps an answer that admits nothing and turns an allow into pending, so
nothing is recorded or filed. The servicing cycle reads the payment authority before
its local reconciliation admits a deadline. The observation instant is the
storefront-clock instant taken before each successful payment read, kept in
`servicing_payment_observations` in the transaction that records what the read showed.
An authority outage delays the setup's return while the buyer's money stays held at
the authority. Once-only deals keep the rule without the barrier, since their buyer
ends at the storefront and nothing earlier can go unobserved.

![A rate deal never delivered, filed at the Agreement's start](diagrams/rate-deal-delivery-deadline.svg)

![A rate deal activated but never available, filed at the Agreement's start once its deadline passes](diagrams/rate-deal-started-never-available.svg)

**A funded instant no read confirms ends at its pool's bound.** Where the payment
authority can be read, a rate deal's funding stop reaches end service as the authority's
own stop, which the watch records. Where it cannot, local reconciliation ends the deal
itself, by one rule in `ServicingCycle` for every deal the cycle services, in both
compute domains and whatever the deal's class. No storefront setting turns it on: only
the deal's pool states its bound. The site, the payments contract and every adapter take
no part in it, and no wire field carries it.

The rule's input is the `deadline` of the latest verified payment view the watch saved
for the deal: the earliest of each rate part's end, funded instant, pending stop and
final stop, the instant past which the payment authority pays for nothing more. A
pending stop counts because the earliest pending stop cannot be withdrawn, but it is
only counted from, never recorded as the end. A verified read either replaces the saved
view, when it shows a later funded instant, or records the mechanism's stop; a failed,
unverified or refused read saves nothing, and a verified one showing neither saves the
same deadline, since the authority's clock may not yet have reached it. So a saved
deadline is unconfirmed exactly while no later read has moved it, and the rule reads no
read instant. Where the deal's delivery record carries a bound N and the storefront's
clock is at or after the deadline plus N, the rule records a final request at the
deadline plus N, never at the cycle's instant
([`adversarial-design.md`, "A recorded instant does not move"](../../../docs/guidance/engineering/adversarial-design.md#a-recorded-instant-does-not-move)),
with source identity `funding-unconfirmed:<deadline>`, source `pool`, cause
`funding_unconfirmed`, actor the seller, evidence each rate part's snapshot reference,
and its classification pending; physical work does not wait for the classification. The
storefront decides on its own clock, since stopping service is the seller's own
decision, and the seller covers the difference between its clock and the authority's
through the N its pool states. Not the rule's: a deal with no bound, no saved verified
view, or a view with no deadline (a once-only commitment); a deadline at or after the
Agreement's end, which the term end ends; a view showing a final stop; a deal whose
selected end is already at or before the deadline plus N; and a deal whose missed
delivery deadline admission holds for a payment observation, which holds the rule as it
holds the term end. The rule compares instants and adds a duration to one; it reads no
balance, amount or price.

A later verified read resolves the pending end through `resolve_correction`, a stop
deciding before any funded instant does. The earliest payment authority stop effective
at or before the recorded end makes the end its echo, whatever the read reports
reserved, since the periods past a stop are returned, not paid: the end is linked to the
stop as its controlling end, with the stop's classification, and nothing is filed. While
that stop's own classification is pending, so is the end, since only a classified end
can control another, and each cycle tries again; meanwhile a stop sharing the end's
instant sorts after it on source identity, so the selected end shows the local end at
that instant, both pending and nothing filed. With no such stop, a saved deadline past
the recorded end — a later funded instant, or a stop effective after it — makes the end
the seller's failure, classified `unentitled_withdrawal`, and journals its
`delivery_end(cause=payee)` filing on the recorded end, delivered when the deal was
available. Whether such an end was lawful is so settled by the authority's own record,
and neither party is judged on the storefront's inability to read it, which no
authority records.

![A funded instant no read confirms: the end at the pool's bound, pending, then resolved by the authority's later read](diagrams/rate-deal-funding-unconfirmed.svg)

**The bound is captured when a deal is first registered.** Each compute domain resolves
a deal's pool from its listing's trusted binding, which cannot change under the deal,
and reads the pool's `unconfirmed_funding_seconds` from the resource-pool projection it
holds in memory, inside the registration transaction, through `registration_funding_bound`
(`market_deal_servicing.servicing`) over core's `read_listing_binding`. The delivery
record keeps the answer in an optional field of its JSON record, and a later
registration does not change it:

| Read at registration | Record | The rule |
|---|---|---|
| A number N | N | Applies with N |
| None: the pool states `none` or nothing, the projection does not carry it, or the binding names no pool | none | Never applies |
| Unavailable: no projection generation held yet, a value that cannot be read, or a registration path holding no reader | unresolved, with the binding's site and pool | Records no end; each cycle reads again |
| A record a marketplace 0.4.0 storefront wrote, the field absent | none | Never applies |

A listing with no trusted binding is refused with a diagnosis (`UntrustedListing`),
never read as none, and a binding lookup that fails fails the registration for its
retry. A deal whose bound is unresolved is delivered as any other: each cycle's local
reconciliation calls the domain's pool-bound reader for its recorded site and pool, in
its own transaction, and freezes the first number or none it answers under the record's
revision (`freeze_unconfirmed_funding`), after which the rule applies as it would have
from registration. A reader that raises or answers malformed is logged, and the rest of
that deal's reconciliation runs. `ServicingCycle`'s default reader answers unavailable,
so a composition that wires none keeps the bound unresolved rather than losing it to
none. The bound is not read live each cycle, which would let a pool edit or a lapse in
the projection move a running deal's bound; an edit reaches only a deal still unresolved
while the projection could not be read. An older storefront refuses a delivery record
carrying the field, so a rollback restores the backup taken before the upgrade.

**When a deal is ended.** A recorded end is physical and local, so the seller's `list`
shows a deal with a recorded end `ended` only when it has ended physically, at the
payment authority and at the dispute authority: its physical progress is `released`; every payment part in its saved payment view has a
final stop or an `end_at` at or before now, and a deal that is not once-only, whose
rate parts the payment authority's view lists started or not, is still billing when
that view lists no part or none is saved; when it names a dispute authority, a
view of that authority is saved and shows no case open; and every `delivery_end`
filing its end journal holds has been answered. Otherwise it is `ending`, and
`DealSummary.ending` names each outstanding condition from the closed codes
`release_pending`, `payment_running`, `case_open`, `case_unobserved` and
`filing_unanswered`.
`kit/deal-lifecycle-contracts` carries each code's text in `ENDING_TEXT`, which
`DealSummary.ending_reasons` pairs with the codes, so every reader renders the same
words and a new code arrives with its text. A repair-required deal is listed
`repair_required` with no codes, and the single-deal `read` carries none. The list
reads the views the servicing cycle's authorities read saves, so a case filed after a
deal is listed `ended` returns it to `ending` with `case_open` once the next read saves
it.

`filing_unanswered` is computed at read time from the end journal, not from a saved
view: it names a journaled `delivery_end` filing intent the dispute authority has
neither accepted nor rejected — unsent, waiting for the Agreement's start, held behind
an earlier filing, pending or of unknown outcome — since such a filing may yet open a
case no saved view shows. A rejected filing shows repair required instead, and a
revision, which the authority accepts at once, shows `case_open` while it waits to be
ruled. The dispatcher journals no answer for a filing it holds back, for the
Agreement's start or behind an earlier filing, so the list's `filings` report one never
yet sent as `delivery-end filing has not been attempted`. The report of open
deals a storefront cannot service applies the same rule, so such a deal stays reported
while a filing of its own is unanswered.

A view is saved only from an accepted read. The authority learns an Agreement from its
first filing, and the mediation adapter (`kit/arkhai-mediation`) takes its first-page
`404 invalid_request` as an accepted read of an empty record, no dispute and no case;
so a deal nobody filed on is observed with no case, in the seller's list and read and
the buyer's read alike, and `case_unobserved` remains for an authority that has not
answered or for which the storefront composed no adapter. That read is not verified.
The authority gives a reader who is no party the same `404`, and no published route
says which account a credential authenticates, so the read rests on a premise the
contract gives no way to check: that the credential authenticates the Agreement's
party. A seller whose mediation credential authenticates another account sees every
unfiled deal, and any case filed against it before its first accepted read, as no
case, so a released, paid deal with a case open can be listed `ended`. That
misconfiguration also shows as its filings refused `filer_not_party` and its
respondent listing empty.

## Background readiness adoption

Seller servicing owns progress after a compute commitment, even when the buyer
disconnects. It observes an already dispatched fulfillment through the domain's
validated delivery path, preserving selected-site/resource identity, evidence,
deadlines and end-service admission. Site activation alone is not proof that the
buyer received delivery. Repeated servicing keeps the same fulfillment and the
original availability instant; it can complete missing result or receipt writes
without dispatching another create.

Readiness observation, site-end recovery and physical teardown are independent
attempts. A failed observation waits for a later servicing cycle without blocking
cleanup. A selected end or expired delivery admission prevents late readiness
from exposing access or reopening delivery. Buyer status and access reads may
observe progress, but they are not required to drive it.

## Buyer surrender and cases

The buyer's canonical `end` verb, `market end` and `market bare-metal end`, is
registered from the buyer half (`register_end_command`) and uses the same lifecycle
client in both domains, with recorded profile signer and storefront trust;
`market bare-metal teardown` is its deprecated alias, printing a notice naming `end`.
For a once-only deal `end` is the surrender below.
end_delivery has no supplied at: the seller signs its durable receipt time and
preserves it on retry
([`adversarial-design.md`, "A decision about time is made on its authority's clock"](../../../docs/guidance/engineering/adversarial-design.md#a-decision-about-time-is-made-on-its-authoritys-clock); [`adversarial-design.md`, "A recorded instant does not move"](../../../docs/guidance/engineering/adversarial-design.md#a-recorded-instant-does-not-move)). It ends delivery immediately, even before fulfillment or
without a financial adapter. Once-only/Alkahest surrender invents no refund or stop;
outside-settlement introductions refuse it. Reads return delivery evidence even
when the authority view is explicitly unsupported or unavailable.

The storefront signs its `end_delivery` answer with the version 3 response
signature under the Agreement's `seller` principal, so the end-delivery receipt
verifies against the Agreement alone. The receipt holds the buyer's request
record with its exact body and the seller's response record with its exact body.
`verify_end_acknowledgement`, from the buyer's ending and deal-servicing's
self-check, verifies both offline through `kit/identity`'s evidence verifiers:
the request against the Agreement's buyer, under the `buyer` role, and the
response with the Agreement's seller as its one trusted principal, which alone
binds its signer, each naming the lifecycle peer operation and the negotiation;
the response must answer the request's ID with a success status. No freshness
applies, since a kept receipt is not a live request. A receipt a buyer's end
journal stored under version 2 holds the version 2 envelopes, still read and
verified by their `protocol`.

When surrender is the selected end, its receipt embeds the dispute adapter's
SignedDeliveryEndClaim(cause=payer, delivered=true) for that receipt instant.
The buyer verifies/keeps it and can file it as concurrence. A payee-signed claim is
the one assertion the authority rules on without a person, and only because of its
direction: signing "the buyer surrendered at T" or "I never delivered" can only
cost the payee, so there is nothing to weigh; an assertion the seller could gain by
is evidence a person weighs against the buyer's own records, and silence rules
nothing
([`adversarial-design.md`, "A party lies to gain, never to lose"](../../../docs/guidance/engineering/adversarial-design.md#a-party-lies-to-gain-never-to-lose)). An uncertain surrender
is retried under the same key before a claim is fixed; a selected earlier seller
end suppresses automatic payer filing. Delivery acknowledgement, payment command
and case protection are distinct outcomes.

A rate deal's normal end is the buyer's own stop: `end` journals the payer's stop at
the payment authority, then sends a stable-key `hint`. With a nonzero payer notice it
sends no `end_delivery`, and delivery continues until watch observes the effective
stop and end service acts. A hint or read failure never changes the stop's outcome
([`adversarial-design.md`, "A courtesy message carries no weight"](../../../docs/guidance/engineering/adversarial-design.md#a-courtesy-message-carries-no-weight)).
When the payment authority cannot be reached, the buyer half keeps the journaled stop
and retries it under the same key, and billing runs until it lands; the storefront is
never a buyer payment-command relay and cannot stop the buyer's billing.
`end --end-now-regardless` sends `end_delivery` after the stop, surrendering service
before the paid notice expires, and escalation reuses the original stop. The buyer's
watchdog sends the same stop
([buyer orchestration, "The buyer's watchdog"](../buyer-orchestration/architecture.md#the-buyers-watchdog)).

![An on-demand rate deal from approval to the seller's list](diagrams/rate-deal-baseline.svg)

![A buyer's end while the payment authority is unreachable: the stop retried under one key, the receipt filed as concurrence](diagrams/rate-deal-buyer-end-payments-down.svg)

Case payloads include exact Agreement, commitment, terms, fixed claim and ordered
exact evidence; no payment attachment is required. The mediation adapter alone
owns interface requests and claim framing, and its kit packages every evidence item,
filed or appended, through one function that takes the producer from its caller: a
party's own evidence names that party, and another service's signed document names that
service. Before filing a `delivery_end` it reads
the Agreement's record, and a claim equal to one already filed there, by either party,
adopts that case's signed filed record. Any other claim is filed at once, as a plain
`delivery_end` case naming no earlier case, under a single-writer reservation of its
own fixed claim in caller-owned storage: only the claim's first caller writes it while
its result is uncertain, its filing key derived from the claim, and another caller
answers pending until it can adopt the signed case. A filing is never retried under a
fresh key, and an append never amends a claim.

Whether a claimed end has come is the authority's decision, on its own clock when the
filing arrives, and no party can guarantee how its clock stands to a filer's
([`adversarial-design.md`, "A decision about time is made on its authority's clock"](../../../docs/guidance/engineering/adversarial-design.md#a-decision-about-time-is-made-on-its-authoritys-clock)).
The adapter therefore refuses no `delivery_end` on its filer's clock and sends it as
given. An authority whose clock has not reached the claimed end answers
`400 invalid_request` and records nothing; while the filer's clock is within five minutes
of that end the adapter answers pending, and the caller sends the identical request again
under the same key, the storefront's servicing cycle or a repeated command, until the
authority's clock reaches it. Five minutes is the tolerance signed exchanges allow
between two parties' clocks; it bounds how long a refused claim is sent again and orders
no two clocks. Further from the claimed end the refusal is final, as the authority's
other refusals are at once.

The caller's claims also hold numbered
order slots in that storage, in the order it first sent them, and a changed claim stays
`Pending` while the caller's own earlier claim is of unknown outcome, since one sent
after it but accepted first would reverse the order in which the authority reads them
as revisions; an earlier claim the authority refused outright holds it back the same
way, the refusal terminal and the deal repair required. The buyer kit files through
the same adapter, so its `delivery_end` filed after a seller's case is filed as a case
of its own, for the authority to route. Initial missing history permits the original
filing, never an acknowledgement without a signed filed entry; an ordinary read takes
it as an accepted, unverified empty record ("When a deal is ended" in
[One end instant, transactional admission](#one-end-instant-transactional-admission)).
Deals a storefront of marketplace 0.4.0 already
answered `repair required` for a changed claim keep that terminal rejection, as every
rejected filing does; the operator handbook gives the procedure for raising such a
deal with the authority by hand
([operator handbook, "What each dispute outcome shows"](../../../docs/operator-handbook.md#what-each-dispute-outcome-shows)).

The storefront's dispatcher sends a deal's journaled filings in the order it journaled
them, and a later one only once every earlier one is accepted or rejected, reporting it
pending until then. The hold is checked filing by filing, so a later filing goes out in
the same pass once the earlier one is answered, and a filing waiting for the
Agreement's start holds the later ones, which wait for the same start. The adapter's
order rests on that hold for a store marketplace 0.4.0's adapter wrote: that adapter
recorded one writer per Agreement, an operation's owner digest naming no claim, and the
record's actors are accounts the adapter cannot tell apart, since no route says which
account a credential authenticates. In such a store only that writer's own operation
goes on to the order slots, and every other claim waits until a `delivery_end` is on
the record; every other store holds a `slotted` marker in that writer's place, written
by the first claim to look. Once the other party's case is on the record the adapter
cannot tell whether the original is there, and an original whose attempt failed at its
read of the authority never reached the order slots, so only the dispatcher's hold
keeps a changed claim behind it.

An existing case read preserves the authority's protection outcome envelope.
Accepted protection must name the requested case, Agreement and transaction;
pending protection must name the requested case and stays pending. Neither
answer is signed filing evidence: adoption still verifies the original signed
record, and a pending or mismatched answer never authorizes another filing.

Either party appends evidence while a case is open; only the payee appends
concurrence. The window matters because triage has no response bound and the
respondent contests with evidence of its own: a buyer that could not answer in the
same case would open a second one to rebut. A closed case takes nothing, and later
evidence is a new case the authority nets against the first. Respondent discovery
journals exact signed concurrence for matching durable facts, or contesting evidence,
before advancing its cursor, kept per dispute authority. Foreign commitments are
skipped and local unresolved rows retry fairly. Deal watch uses the same
case-keyed answer, waits rather than replacing it, and may advance on confirmed
closure. Discount-only rulings do not end delivery. SCM preserves signed aggregate
penalty answers without inventing per-part monetary decomposition.

## Seller notice and administrator interruption

A spot seller's notice is one command at the payment authority. It runs through the
seller-authenticated, negotiation-keyed lifecycle `submit` as kind `notice`, admitted
only when the accepted Agreement — never today's listing — grants the payee a stop
entitlement and its adapter supports rate stops. It submits the stop at once with the
explicit affected parts and an optional future `at`, which cannot shorten the
authority's notice. The authority hosts the pending stop and its `partialPeriod`, so
nothing schedules a stop locally and the storefront need not resume for it to take
effect; the command returns the authority's pending stop and effective time, or
pending, unknown or rejected, and a lost response is resolved by `read`. An earlier
buyer stop wins at the authority, and repeating the notice cannot postpone it.
Lifecycle `read` and `list` expose each part's pending and final stops
(`authority.parts`). A stop request stays distinct from a final stop and never ends
delivery. The read and list carry every field of their models, defaults included, and
the client shipped with the storefront reads every deal shape they serve. The operator
verb is `deals preempt <negotiation-id>` in both storefront CLIs, through the typed seller
lifecycle client, printing the authority's outcome unchanged. An on-demand refusal
names `delivery_end` as the path for actual seller non-delivery only, and files
nothing.

![A spot seller's notice and an earlier buyer stop, the earliest pending stop winning at the payment authority](diagrams/rate-deal-spot-notice.svg)

Administrator interruption states its cause, `interruption_kind = preemption |
failure`, beside a free-text reason. `kit/deal-servicing`'s seller half classifies it,
and both compute storefronts mount the administrator route over that classification:
preemption is `notice`, refused without a payee entitlement; failure journals the
operator end, then files `delivery_end(cause=payee)` and drives physical teardown side
by side. A rate deal, recognised by the committed `SellerDeal.once_only`, must state
its kind; a once-only deal defaults to failure, as the released route's callers
expect. The operation key is derived from the request when the caller sends none, and
a same-key retry changing the administrator or reason is refused.

## Site evidence and retention

The site records intended-end payload, its `site.lease_ended` event and the signed
report atomically with its ending transition, before teardown, and the report's
push to the storefront is a separately acknowledged consumer of that event. Stored
signed wrappers
survive retries and signer changes; authenticated lease reads recover the same
bytes. Both parties retain obtained reports. The site report is independent
signed evidence, not a payment stop, delivery attestation or proof of free capacity
([`adversarial-design.md`, "A signed record is its signer's claim"](../../../docs/guidance/engineering/adversarial-design.md#a-signed-record-is-its-signers-claim)).
A buyer verifies it directly only with independent trust in the site signer;
otherwise it keeps the bytes for adjudication. A seller can withhold a report,
so buyer protection cannot depend on receiving it
([`adversarial-design.md`, "The party a record protects keeps it"](../../../docs/guidance/engineering/adversarial-design.md#the-party-a-record-protects-keeps-it)).
See [site capacity](../site-capacity/architecture.md#intended-end-evidence) and
[physical provisioning](../physical-provisioning/architecture.md#lease-end-report-delivery).

**An activation lapse is classified by its cause and its phase.** A site that claims
an unactivated lease at its activation deadline reports cause `activation_lapsed`,
phase `activation` and the deadline as its claimed deadline, beside the phases `lease`
and `reservation`. The site's deadline is its capacity safeguard, recorded from its
own commit, not the buyer's: the deadline is met by the storefront's durable
`available` record, and the storefront's own deadline rule and its `delivery_end`
filing never wait for the report. `classify_site_end`
(`arkhai_compute.end_classification`) reads an activation-phase report by its cause
alone, from the deal's classified ends (`ClassifiedEnd`, which `site_classification`
builds from the journal's requests and their classifications), its own `deadline`,
and whether a payment observation is still awaited:

| Report | Classification |
|---|---|
| `activation_lapsed`, the storefront's own missed `delivery_deadline` end recorded | an echo of it, whichever instant is earlier |
| `activation_lapsed`, a lawful end recorded at or before its instant | an echo of the earliest such end |
| `activation_lapsed`, the deal's own deadline passed strictly before its instant and not yet recorded | pending: end service records that missed deadline with its filing at its next admission, and the report then echoes it, so classifying it first would file one failure twice |
| `activation_lapsed`, nothing available and no payment observation awaited | `activation_lapse`, the seller's failure, with its never-delivered filing |
| `activation_lapsed`, otherwise | pending |
| `release_failed` with phase `activation` | an echo of the `lease_ended` end classified at the same instant; pending until that end is classified |
| any other cause with phase `activation` | pending |

A deadline passes only after its instant, as end service counts it, so a lapse at the
deal's own deadline is the seller's: pending there, it would wait for a missed
deadline end service never records behind a report already ending the deal at that
instant. A report naming the activation phase while something is available stays
pending, since the storefront recorded availability the site never saw activated.
Whether a payment observation is awaited is end service's own rule, which its
deadline barrier applies: `payment_unobserved(session, record, instant)`, exported by
`kit/deal-servicing`'s journal, answers true for a deal that is not once-only until a
payment observation is made at or after the instant, and false for a once-only deal or
one with no seller projection. Both storefronts' callers of the classifier — the VM
storefront's `end_classification.py` and the bare-metal storefront's `lifecycle.py` —
ask it at the report's instant. A site failing a direct release out of `leased`
records the end report its claim names first, in the same transaction, so a release
failure never stands as a lapse's only report ([site capacity](../site-capacity/architecture.md#intended-end-evidence)).

**A report outside every deal is acknowledged.** The site records a lease-end report
for every release, an administrator's reservation's included, and parks a destination
that answers 404 as one that takes no reports. Both compute storefronts therefore
answer a report pushed by the reporting site's own service peer for a reservation none
of their deals holds with `{"status": "no_deal"}` and record nothing, after checking the
caller and that the path names the report's reservation, so one administrative release
never stops the site's later reports to the storefront.

Evidence is keyed by negotiation because acceptance precedes commitment. Both
parties keep the counterparty's signed acceptance-path message, peer envelopes,
obtained authority records, site reports and end requests/effects separately from
replay state. Administrative acceptance retains its author. Seller assertions,
buyer observations and independent records are distinct classes; seller available
is not conclusive proof against a buyer's access-failure evidence.

Retention eligibility is one frozen Agreement window after the latest observed
delivery end/physical recovery, every part's final payout and every case close.
Incomplete or unavailable observations retain evidence; first observed completion
instants do not slide on refresh. Uncommitted acceptances use acceptance expiry.
Buyer prune refreshes before deletion; seller watch composes the observer and
refresh-before-prune API, but production storefronts invoke no prune trigger and
therefore retain evidence indefinitely. Deals without terms/adapters are retained.

## External authorities

The following is context from the published authority contracts, not requirements
that SCM implements or a claim that a particular hosted deployment runs them.
Only those authorities decide/apply money; SCM derives authorized inputs, verifies
and reports their records, and ends delivery from a recorded delivery ruling.

SCM's interface to the dispute authority ends where the authority's public client
ends — filing, appends, the respondent listing and record reads — and SCM depends
on no endpoint that client lacks, such as the authority's private operator API.
The interface, credential, errors and policy are the authority's own: SCM files,
appends and observes, and never decides or applies a case. An operator's ruling,
and the interaction between mediation and payments, are qualified by the payments
service's own live tests.

Payments is a per-part ledger: reverse can partially/repeatedly return held money;
release/fees are its own. A case protects only money for which payments accepted
the authority's idempotent extend, before payout. Extensions have independent refs;
lifting one case cannot release another case's hold. Normal end-plus-window payout
and agreed finite/unbounded caps constrain extensions. Late cases cannot recover
paid-out money. Funding and scheduled rate stops are authority behavior, not local
clock-derived corrections. A storefront's end on a funded instant no read confirms is
its own delivery decision, not a correction of the authority's record, and asks nothing
of the payments contract: no operation, field or behaviour, and the payments kit sends
nothing new. A billing horizon the payee advances at the authority, stopping the part
when it lapses, is in no published contract, and would bound billing by the seller's
liveness rather than by what the deal funded; a buyer's protection against a seller that
fails is its own stop at the payment authority and a case over held money.

The published per-part contract carries authorities per part — `{stop: [{account,
notice, partialPeriod}], reverse, extend, start}`, `start` on rate parts — and
`partialPeriod` ∈ `charged | returned | prorated | chosen` on stop entries, on every
part end and on the pending and final stop records. An entitled stop takes effect at
`max(at ?? now, now + senderNotice)` at authority receipt and is never backdated
([`adversarial-design.md`, "A decision about time is made on its authority's clock"](../../../docs/guidance/engineering/adversarial-design.md#a-decision-about-time-is-made-on-its-authoritys-clock); [`adversarial-design.md`, "A recorded instant does not move"](../../../docs/guidance/engineering/adversarial-design.md#a-recorded-instant-does-not-move)).
The earliest pending stop wins and cannot be withdrawn; no stop privilege is implied by a
role, and there is no payee waiver of payer notice or payer early release. Approval
reserves the first batch; periods begin at the payee's `start` but stay reserved until
the period ends or the part stops. Exhaustion stops every co-funded part at
`fundedThrough`, and a part's `end` stops it, each with cause `terms`, even if no party
acts. A stop's `settled` figures are not restated after a later reversal, so
reconciliation reads the recorded reversals, and approval answers
`409 insufficient_funds` when the payer cannot cover the first reservation. Declaring
any rate treatment presupposes that the payment authority executes the dispute
entry's `chosen` stop, which no double can establish: SCM's live verification compared
hosted authorities' stops and rulings, in test mode, with the lane doubles'
([test compatibility, "Payment evidence ownership"](../test-compatibility/architecture.md#payment-evidence-ownership)).
The producer's stop-retry vectors are fixed-clock fixtures.

**Rule systems.** A case is ruled under a rule system: a named chain of adjudicators at
the authority, each of which in order rules the case or declines it, and the dispute
types the chain takes. A case none of them rules waits for the authority's operator. The
Agreement may name one, in `settlement.lifecycle.adjudication.rule_system`; a case whose
Agreement names none, or one the authority does not hold, takes the authority's default,
and so does a case of a type its rule system does not take. The authority refuses no
name. Its public description, which anyone may read, lists its rule systems, each its id,
its dispute types and its chain, and names the default. The mechanical rules are one
adjudicator of a chain, so one authority can hold a rule system that rules a payee's
filing without a person beside one that leaves every case to its operator.

SCM names a rule system and does nothing else with the name. A seller's options carry the
one the authority's `[[Dispute]]` entry states, or omit the key, so an option naming none
is the bytes it would be without the term; the Agreement then fixes it for the deal. A
buyer whose own entry states one accepts no option naming another or none
([buyer orchestration, "Compute terms before approval"](../buyer-orchestration/architecture.md#compute-terms-before-approval)).
The storefront files, contests and services by what the authority records, whichever
adjudicator ruled. Because a wrong name is refused nowhere, it is found only against the
public description, which a storefront's `check-mediation` command reads when its operator
runs it; publication never reads the authority, so an authority's outage stops no seller
publishing. Two gaps follow: a well-formed name the authority does not hold is published
and signed where nobody ran the command, and a rule system the authority drops while a
seller is live shows only when the command is run again
([operator handbook, "Payments access"](../../../docs/operator-handbook.md#payments-access)).

Mediation verifies the case-carried Agreement against mandate.deal. Its one claim
is delivery_end {ended_at, delivered, cause=payee|payer}. Signed concurrence binds
the Agreement digest, exact claim and Agreement seller, framed through identity
under arkhai.mediation.delivery-end-claim.v1 for ed25519/eip191. Mechanical rulings
require a rule system holding the mechanical rules, payee filing or valid seller
concurrence, clean Agreement mapping, non-prestart time and no prior mechanical
delivery-end ruling, a revision apart (below). Other cases go to the chain's next
adjudicator, then to the operator; silence never rules. The signed basis is payee_filed,
payee_signed, operator or adjudicator, and a ruling on the last names the adjudicator's
id and record key, which SCM preserves. In test and mock modes alone the authority offers
an adjudicator, `contested-payer-end`, that rules a payer's `delivery_end` the payee has
contested, standing in for a person: a delivery end, a stop of a part still running, then
a reverse.
No response bound is asked of the authority and none is a gate: a binding bound ends
cases filed faster than they can be ruled in default judgements against someone, and
one large enough to avoid that is no bound
([`adversarial-design.md`, "A ruling is bounded in time where records decide it, and in cost where they do not"](../../../docs/guidance/engineering/adversarial-design.md#a-ruling-is-bounded-in-time-where-records-decide-it-and-in-cost-where-they-do-not)). Parties agree to their authority before
the deal, and a seller mistreated by one chooses another for its next deals; the
marketplace does not protect a party from its own chosen mediator. The authority's
description states no time to rule, and SCM shows none.

For cause=payee the authority stops rates now returned, and reverses held earnings
since the fixed end and non-setup once unserved share. It then caps the penalty at
remaining held earnings in mandate order
([`adversarial-design.md`, "A ruling reaches only what its authority has jurisdiction over"](../../../docs/guidance/engineering/adversarial-design.md#a-ruling-reaches-only-what-its-authority-has-jurisdiction-over)):
a 2400 minor-unit penalty with only 900 of earned amounts still held after refunds
reverses 900, not 2400 or money already paid out. A never-delivered rate deal whose billing started before the deadline
has everything earned since the Agreement start reversed, so its buyer's net charge
is zero. For cause=payer it preserves priced
notice/treatment, nets prior accepted/pending stops/effects, keeps non-setup once
and applies no penalty. A missing or `chosen` payer entry is not
ruled mechanically and goes on along the chain. Past
remedies use present stop plus held-money adjustment, never a backdated stop
([`adversarial-design.md`, "A recorded instant does not move"](../../../docs/guidance/engineering/adversarial-design.md#a-recorded-instant-does-not-move)).
Setup is once with encoded end at/before Agreement start and returns iff
delivered=false for either cause. Effects/extension lifts belong to the authority.
Its filing response reports each part's protection or its own pending/error,
not a payments response passed through. No SCM computed remedy substitutes.

**What SCM relies on the dispute authority for in a revision.** A storefront that
records an earlier seller failure after a `delivery_end` case is already on the
Agreement files the changed claim at once, as a plain `delivery_end` case naming no
earlier case
([Buyer surrender and cases](#buyer-surrender-and-cases)), and relies on the dispute
authority for four things:

- **R1.** A payee-endorsed `delivery_end(cause=payee)` filed on an Agreement holding
  an earlier `delivery_end` case is a revision of the latest such case, in the order
  the authority accepted them, when its `ended_at` is no later than that case's claim,
  whichever party filed that case. A revision is ruled mechanically, outside the
  once-per-Agreement guard on mechanical rulings, at most once per revised case. A
  claim with a later end, or one the payee did not endorse, goes on along the chain.
- **R2.** A revision's effects are its own claim's, net of what every earlier case on
  the Agreement applied: rate stops and reversals as for any later case, once parts
  only the unserved share not already reversed, and the premature-stop penalty at most
  once per Agreement. The operator's default effects net the same way.
- **R3.** A revision is accepted and protected at once, and ruled only after every
  earlier case on the Agreement has closed or applied all its effects.
- **R4.** The authority's public description says so, the mechanical rules of the rule
  system the deal takes naming `revisions` for `delivery_end`, and its published vectors
  carry a trace of a payee revision ruled against an earlier mechanical ruling.

R1 keeps the endorsement principle above: the authority rules without a person only on
a claim endorsed by the side it costs, and moving the end earlier costs the payee, who
files it. The authority identifies the revised case from its own record, so nothing
beyond the published filing goes on the wire: under a rule system without R1–R4 the
same filing is an ordinary second case on the Agreement, which goes on along the chain to
its next adjudicator, then to an operator. Either way the deal shows `case_open` while the revision waits, and the
storefront records the delivery end the revision's ruling applies as it records any
ruling's, sending no stop or reversal of its own.

![The site's end the storefront has not heard of, the buyer's case, then the payee's revision](diagrams/rate-deal-site-end-unheard.svg)

![Interrupted case effects, and a revision ruled net of the earlier case](diagrams/rate-deal-interrupted-effects.svg)

A hosted authority whose mechanical rules name `revisions` rules a VM deal's revision,
filed once the site's earlier end has reached the storefront, in two states. After the
seller's own `delivery_end` ruled at a later end, the revision's basis is `payee_filed`,
its effects `end_delivery` at the earlier end and a stop whose reversal returns only the
earnings between the two ends. After a buyer's surrender ruled on basis `payee_signed`,
the revision's stop reverses what the payer's own stop charged past the site's end, and
the Agreement's first premature-stop penalty is taken from what is left. In neither does
an earlier ruling take a penalty, so that the penalty is taken at most once per Agreement
rests on the producer's `payee-revision-after-payee-ruling` trace
([test compatibility, "Payment evidence ownership"](../test-compatibility/architecture.md#payment-evidence-ownership)).

## Current limits

- The Agreement pins dispute origin and record key for deal/case life, potentially
  unbounded. No mid-deal address/key rotation is followed: a new origin is not
  redirected to and a new signer fails verification. SCM assumes each environment's
  payments receipt key stays stable for a deal's life, since the payments service
  publishes no retention commitment or rotation announcement; a key change is a
  drained cutover, run from the operator handbook, and addresses neither dispute
  identity history nor a signed successor hand-off.
- How the dispute authority dismisses and rules cases, which rules its rule systems hold
  and its continuity are its own published policy and procedures; SCM's operator
  handbook states what SCM relies on and points to that policy rather than
  restating it.
- An unresolvable unanswered counterparty case holds that deal's dispute cursor;
  respondent discovery at its authority continues and repair rows rotate, but later
  per-deal events wait for its answer journal or confirmed closure.
- The mediation read of an Agreement nobody filed on is unverified: under a seller
  credential authenticating another account, a released, paid deal with a case open
  can be listed `ended`
  ([One end instant, transactional admission](#one-end-instant-transactional-admission)).
- Storefront retention has no production prune trigger. No real bare-metal host
  access/revocation qualification is established by mock/in-process passes.
- Which hosted targets run a mediation authority, and at which revision, is the
  deployment's and the authority's maintainers', outside this repository. Isolated
  local real-authority runs do not upgrade or qualify a hosted target.
- A storefront that is not running ends nothing: the site keeps no deadline on an
  active lease, so a rate deal's lease runs on, the seller serving unpaid, until the
  storefront returns or an operator ends the lease at the site. A deadline the
  storefront renews and the site enforces would end a working, paid lease for the
  seller's own outage; it is revisited when a site's operator is not its storefront's.
  A pool stating no `unconfirmed_funding_seconds` serves on while the payment authority
  is out of reach, and the end on a funded instant no read confirms, with its
  resolution, is proven against the lane doubles alone. Rate deals' delivery and
  servicing, rate commands, the rate buyer end and seller notice are proven against
  in-process authorities and the lane doubles; against hosted authorities, in test mode
  and on mock provisioning, payment outputs are compared live in both domains and dispute
  filings and rulings on VM deals, each a boundary comparison testing nothing downstream
  of the authority's output. A person's ruling of a contested case, the premature-stop
  penalty taken at most once across two payee rulings, one penalty taking two parts, the
  reversal a buyer's surrender ruling makes past that surrender, and the consolidated
  rate and ruling matrix are not qualified against a hosted authority.
- The mediation kit reads a refused claim's cause from its timing: the contract gives a
  `delivery_end` whose end the authority's clock has not reached the refusal it gives a
  malformed filing. So a claim whose authority's clock trails the filer's by five minutes
  or more can be refused for good, and a malformed filing near its claimed end shows
  pending until five minutes past it
  ([Buyer surrender and cases](#buyer-surrender-and-cases)).
- API-credit options carry authorities/holds and validate authority identity, but
  their roles compose no lifecycle evidence/watch/respondent or buyer filing path.
  Reversal consequences for already-issued credits are unspecified.
- An Alkahest deal whose obligation the settlement worker leaves `manual_required`
  ends nothing in either compute storefront; the bare-metal storefront's system status
  counts such obligations, and the VM storefront reports no count of them.
- Hosted bonds, specialized Alkahest arbiter/adapter, independent delivery
  attestation and broader automatic adjudication are not implemented. Alkahest is
  used at the user's own risk; current claims remain enforceable only at the
  authorities their committed mechanisms support.
