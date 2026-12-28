---
tags: [engineering, adversarial-design]
---

# Adversarial design

How a system is designed when its components answer to parties that do not trust one
another: who decides each thing, which of another party's claims are acted on, what a
time, an order, or a deadline means between them, what a record proves, how a dispute is
ruled on, and what a ruling can enforce. The sections build on one another and read in
order: the parties, authority, claim admissibility, clocks, order, deadlines, evidence,
dispute adjudication, enforcement, and the questions a design answers.

Adversarial design guidance applies where two components could each decide something
and could answer to different parties, even while one owner runs both. A component
with no counterparty, such as a tool one team runs against resources it controls, is
outside it.

The examples share one cast. A *customer* buys from a *shop*. The shop ships from a
*warehouse*, a separate business. A *payment processor* holds the customer's money, and
a *dispute authority* they all accepted beforehand rules on a dispute between any of
them.

## The parties

A *party* is whoever controls a component and answers for what it does. A design assumes
that every party is rational and stands against the others: it acts for its own
interest, it can and will lie where a lie benefits it, and it cannot be assumed to run
the software it was given. Each later section rests on these assumptions.

### Components are judged as separate businesses that disagree

Where two components could each decide something, the design judges them as if they were
separate businesses that disagree, each acting for its own interest. The judgement holds
while one owner runs both: it is what keeps the boundary sound on the day they are run
apart, and what makes each component's obligations to the other explicit before then.

### A party may stop, cheat, or break

A party departs from what a design expects in one of three ways. It *stops*: it crashes,
runs slow, or goes silent. It *cheats*: it departs from design where that pays and it
expects not to be caught. Or it *breaks*: a defect, a misconfiguration, or a compromise
makes it do anything at all, against its own interest included. A party may stop at any
point, and the other parties cannot tell a crash from a choice to go silent; the design
does not ask them to.

### No party relies on the counterparty's software

Anything a counterparty sends is handled on its own terms; a decision from the receiving
party cannot rest on an understanding of the code of the sending party. A party cannot
rely on the counterparty running a particular client, or on that client filling a field
sensibly.

### An administrator acts as its operator, never as another party

A component's administrator is the party that operates it, and reaches what that party
owns. Every operation on the operator's own resources admits the administrator: a role
that could administer the whole component but not one named operation only obstructs the
person holding it. Where an operation's authorization binds the caller to a matter as
one of its parties, the administrator is never admitted as that party. It acts there
only through operations of its own, which record it as the administrator, so a party's
history holds only what that party sent. A shop's administrator may cancel any order as
the shop; it never places or withdraws an order as the customer.

## Authority

Two parties that disagree need a way for their disagreement to end. It ends at whichever
of them decides, or at a neutral third party that is given authority over how the
disagreement is resolved.

### One party decides each thing

Every decision on which two parties' information could conflict is made by exactly one
component, the decision's *authority*. Authority follows what each party can see and
what each controls: the authority is the party that can make its answer stick. Every
other party can only advise the authority or supply it with evidence. A warehouse that
never sees an order's price cannot refuse an order on price, and a shop cannot make the
warehouse ship stock it does not hold: the shop is the authority on price, the warehouse
on what ships.

### Either party can refuse more, and neither can make the other accept

Either party can refuse more than the other would; neither can make the other accept. A
rule one party declares but does not or cannot enforce is therefore advisory to the
other, whatever its wording.

### A copy of another party's rule only avoids a refusal

A party may mirror an authority's limits or hold a copy of its state so as not to
promise what the authority will refuse. The copy decides nothing. It may be stale, and
the authority's answer when asked is the decision. The shop checks its copy of the
warehouse's stock before it takes an order; the order ships only if the warehouse,
asked, still holds the stock.

### A value declared to the deciding party can only ever be advisory

A value one party declares about a decision another party holds can only ever be
advisory. The deciding party may adopt it, replace it, or ignore it, and its own
resolution decides. A warehouse that suggests a retail price for the goods it stocks
gives the shop a suggestion. The price to a customer is the one the shop actually sets
regardless of that suggestion.

### Omission states no commitment

A term omitted in a statement makes no commitment on it. It is not an error, a default
value, or a declaration that the value is null. A term that is present but cannot be
read is not an omission and is never treated as one, and an unreadable declaration is
not a withdrawn one. A catalogue entry that states no delivery time promises none; an
entry whose delivery time cannot be parsed is a fault to report, not a promise of "any
time", and not a product withdrawn from sale.

### An authority speaks for its own records and nothing else

A party learns an authority's decision from the authority itself, never from a peer's
account of it. In turn, an authority's record speaks only to what that authority decided
or observed. A shop can only answer for its own listings and prices, not for payment
records it only receives secondhand from a payment processor.

### A courtesy message carries no weight

A party that has acted at an authority may also tell its counterparty, so the
counterparty learns sooner. The notice is a courtesy: its loss changes nothing, and the
counterparty learns the same thing from the authority.

### An authority that cannot be reached has said nothing

An authority's silence is not its answer. A party that cannot reach an authority holds
what it last verified, marked as stale, and treats the question as open. It does not
read the silence as a negative, and it does not present the old answer as a current one.

### A design states what each third party is relied on for

Every party a design relies on is a way for it to fail. For each authority the design
states what it is relied on to do, what the parties hold if it does not, and what it is
not relied on for. A payment processor is relied on to hold the customer's money and to
apply a stop when it receives one; it is not relied on to know whether the goods
arrived.

### No party's protection depends on its counterparty

What protects a party is an act it can take itself at an authority, and the evidence it
kept. It is never the counterparty's cooperation, presence, or software. A customer who
wants to stop paying tells the processor, which holds the money; a design in which the
customer must ask the shop to tell the processor protects the customer only while the
shop is willing.

### Work a party can do alone does not wait for others

A party's own work proceeds without another party's classification, filing, or ruling of
the same event. And an effect that must happen at a future instant is lodged with the
authority that will apply it, so it happens whether or not the party that asked is still
running when the instant comes.

## Claim admissibility

Everything that arrives from another party is a *claim*: its sender's statement, which
may be wrong, stale, or false. This section sets out how strong a claim is, and the
conditions under which the party that receives it acts on it.

### A party lies to gain, never to lose

Each party is assumed to say whatever benefits it and to say nothing false that harms
it. A statement is therefore read by its direction. One that could only cost the party
making it is accepted as honest, since nothing is gained by making it falsely. One the
party could gain by is a claim, weighed with whatever else is known. A shop that says
"the customer cancelled before we shipped" gives up the sale by saying so and is
believed; a shop that says "we delivered on time" keeps the payment by saying so and is
not believed on its word alone.

The test is applied narrowly. Each statement is validated on its own merits against
everything else the party could have said or left unsaid under the rule that will decide
the matter: a statement that costs its maker something is still self-serving when the
truth would have cost more. A shop that admits "we shipped a day late" when it never
shipped has chosen the cheaper admission. Other assertions in the same message earn
nothing from the one that is against interest. The test can also fail where the
statement also harms someone else, since that harm may motivate the statement even if it
also harms the party.

A signed statement can be used against the signer whether or not it is true. Being bound
is not equivalent to being believed.

### A claim is admitted on the first footing that applies

A party handles each input a decision needs by the first of these that applies.

1. **Derive it.** An input a party needs is derived from that party's data in preference
   to data from another party. The shop computes an order's total from its own prices,
   not from a total the customer's request carries.
2. **Verify it against its authority's record.** Where the input is another party's to
   decide, it is checked against a record that party signed, or against a digest of a
   retained copy of that record, and never against a copy the claimant supplies with the
   claim. The customer checks a quoted discount against the price list the shop
   published, by the digest the quote names.
3. **Accept it where a lie costs only the sender.** An input that cannot be derived or
   verified is accepted when a false value could only harm the party that sent it ([A
   party lies to gain, never to lose](#a-party-lies-to-gain-never-to-lose)).
4. **Bound it.** An input that is none of these is accepted only within a limit the
   receiving party sets for itself, so that a false value costs the receiver no more
   than it has already agreed to bear. A warehouse that holds stock until the pickup
   date the shop names holds it no longer than its own maximum, whatever date the shop
   sends.
5. **Refuse it.** A message missing what it must carry is refused, rather than read as
   asking for less.

A claim in its sender's favour that costs nothing to make and cannot be checked tells
the receiver nothing, and tells less the more the two parties' interests conflict. Such
a claim becomes worth reading only when making it falsely is costly — a deposit
forfeited when it is proven false — or when it can be checked later and the sender knows
that. No decision ever turns in a sender's favour on its unchecked word.

### An input is judged where it is acted on

The check that refuses a bad input sits at the point that acts on it. An earlier check,
at the edge or in a client, may refuse sooner, and spares the sender a wasted exchange;
it never stands in for the check at the point of action, since nothing guarantees a
message passed through it.

### Pending never allows, and later evidence only narrows

Where a party needs an authority's answer before it acts for another's benefit, a
missing, unverifiable, or regressing answer is pending, and pending permits nothing an
allow would. An answer that changes after the party has acted on it can hold further
steps back; it never advances one.

### A party's own log is believed as far as others hold commitments over it

A party can drop or rewrite any record of its own that nobody else can check. Its log
binds it only as far as another party holds a signed commitment over it: a digest of the
log's head carried in each message the party sends, or lodged with an authority. A
record covered by a commitment someone else holds cannot be altered or left out without
the contradiction showing, and a party that shows two readers two histories must keep
the two apart for ever. For the same reason a record produced only once a dispute has
begun, over which nobody else held a commitment at the time of the event, is its maker's
later account and no more.

### A message has one meaning, and is recognised whole before it is acted on

The valid messages of an interface are defined exactly. A receiver checks a whole
message against that definition before it acts on any part, and refuses everything else
with an explicit error; it does not repair a message or guess what its sender meant.
Every reader of a message, the receiver today and a dispute authority later, must read
it the same way, so a message has one canonical encoding, no field means two things, and
each malformed case has a stated handling. Tolerance does not stay local: a malformed
message one receiver accepts becomes one every receiver must accept.

### An interface leaves its sender few choices

Every choice an interface leaves open is one a self-interested party makes in its own
favour without being provably wrong. An interface therefore admits few valid messages in
each state. An optional field has a stated meaning when absent ([Omission states no
commitment](#omission-states-no-commitment)); two forms the receiver must treat alike
are not both offered; and a value the receiver can derive is not accepted at all.

## Clocks

Parties do not share a clock. Each has its own, the clocks differ by an amount no party
knows exactly, and a message takes an unknown time to arrive. What a single process does
about its own clock is [Implementation, "One time source per
process"](implementation.md#one-time-source-per-process); this section is about what a
clock reading means between parties.

### A timestamp is its source's claim

A timestamp is its source's claim, never an authoritative fact. At best it tells the
receiver what the sender's clock read; latency, skew, and dishonesty can each make it
wrong for every other party.

### No two parties learn a thing at the same moment

Over a channel that can lose or delay messages, no exchange of messages makes two
parties certain of the same fact at the same moment, and the sender of the last message
in any exchange never learns from the exchange whether it arrived. A design therefore
never requires both parties to know that a deadline has passed, or that a message was
received, before either may act. Each acts on what the authority has recorded, and the
design states which party bears the loss of the final message.

### A decision about time is made on its authority's clock

Whether an action met a deadline, and when a period began or ended, are decisions, and
each has one authority. The only clock that counts for the decision is that authority's.
The authority records any instant required for its decisions from its own clock as it
acts on the request. Another party's time enters the decision only as a claim, by the
rules of [Claim admissibility](#claim-admissibility). A customer's cancellation takes
effect when the payment processor receives it, on the processor's clock, regardless of
any time claims included in the customer's request.

### A recorded instant does not move

The instant an authority records for an event is recorded once. A retry of the same
request is answered with the instant first recorded; a later observation of the same
event does not slide it; and no later act backdates it. A remedy for something in the
past is applied in the present, as an adjustment, rather than by rewriting when the past
event took effect.

### Freshness is a tolerance, not an order

A receiver may refuse a message whose timestamp lies too far from its own clock. The
tolerance is an allowance for skew and latency that keeps honest parties working.
Passing it shows the message is recent enough to act on; it orders the message against
nothing, and every bound the receiver enforces is still checked at the receiver's own
clock.

### Where two clocks must agree, the party that depends on it covers the difference

Where one party's safety rests on another party's clock having passed an instant, the
bound on how far the two clocks may differ is stated, and the party whose safety depends
on it waits that bound out. The party that checks applies no leeway of its own: leeway
at the checker widens every window the other party must then cover, and makes the
checker's constant something every other party has to know. A processor refuses a
voucher from the second its own clock reaches the voucher's expiry; the shop that wants
to issue the same voucher number again waits past the expiry by more than the two clocks
can differ.

### Instants too close to tell apart are decided without them

Two instants recorded on different clocks are ordered by their timestamps only when they
differ by more than the clocks' stated accuracy and any tolerance the comparison allows.
Closer than that, the timestamps do not say which came first. A design that compares
such instants therefore states how the decision is made as if neither carried a time at
all: by the authority's own recorded sequence, by one message naming the other, or by a
stated rule that favours one side. A shop whose returns period closes at an instant on
its own clock, shown a carrier's scan timed within the tolerance of that instant,
decides by the rule written in its terms, in the customer's favour say, and not by which
clock read a second earlier.

## Order

Many decisions turn on which of two things came first, or on whether a thing came before
or after an instant. Between parties, "first" has no meaning until the design says who
observed the order or what proves it.

### Each receiver's order is its own

Any receiver, a dispute authority included, orders the messages it receives by its own
arrival, and that order holds only for that receiver. Two receivers of the same two
messages may each, correctly, record a different order.

### Origin order is proven only by derivation

No party can prove the order in which two messages were originated or sent unless the
later is derived from the earlier, for example by carrying a digest of it. A design that
needs an origin order between two parties' messages makes the later message carry that
derivation.

### A message names what its sender had seen

A message that answers an earlier message, or acts on a record its sender read, names
that message or record by digest. The chain this forms proves the order of the messages
in it. It also fixes what each party knew when it acted: a party cannot later say it had
not seen what its own message names, and cannot be held to something issued after. A
dependence the messages do not state is invisible to every other reader, who may fairly
order the two the other way.

### One authority's sequence orders its own decisions

A design that needs only a single authority's order relies on that authority's own
recorded sequence. The sequences of two authorities are separate, and no order between
an entry in one and an entry in the other is inferred from them.

### A signer's statements on one matter are numbered

Each signed statement a party makes about one matter carries a number that only grows,
such as a counter or a strictly increasing timestamp. Two different statements under one
number are, by themselves, proof that their signer told two stories.

### Ties are broken by a stated rule

Where two events an authority must choose between carry the same instant, the
authority's recorded choice decides, by a rule stated in advance over stable properties
of the events, such as their source. A party that is not the authority never substitutes
its own arrival order for that choice.

### Before and after are proven in different ways

That a record existed before an instant is proven by a receipt: an authority's signed
statement, over the record's digest, of when the authority received it. That a record
was made after an instant is proven by what the record contains: something that could
not have been known earlier, such as the digest of a record the authority issued at that
instant. A record that names an earlier record and is itself receipted is placed between
the two. A party that will need to show it acted by a deadline therefore acts at the
deadline's authority, or obtains that authority's receipt, and does not rely on its own
timestamp.

### A write is conditioned on the state it read

A write that follows from a read takes effect only if the state it read still holds, so
a stale read cannot undo a fact recorded since. The same holds across a boundary: a
request built from something its sender read names what it read, and the authority
refuses it when that has changed.

### A retry is the same request

A request carries a stable identity its sender chooses. The authority recognises an
exact repeat as the request it already received and never applies it a second time: it
answers from the outcome it recorded for the first, or runs again an operation that is
safe to repeat ([Implementation, "Idempotent
operations"](implementation.md#idempotent-operations)). It refuses a repeat that changes
the request, with nothing written. A sender whose acknowledgement was lost therefore
repeats the request under the same identity, rather than doing it twice. Deliveries of
events follow the same rule ([Eventing, "Delivery is at least once per destination,
under a stable
identity"](eventing.md#delivery-is-at-least-once-per-destination-under-a-stable-identity)).

### An unknown outcome is neither success nor failure

A request to another party ends in one of four ways: accepted, rejected, pending, or
unknown, when no answer arrived. Unknown is its own outcome. It is resolved by reading
the authority or by repeating the request under the same identity ([A retry is the same
request](#a-retry-is-the-same-request)), never by assuming either result.

## Deadlines

A deadline is an instant by which something is owed. What makes it hard between parties
is the case in which the thing does not happen: an absence is not a message, and it is
established only after the instant has passed, by whoever holds the record. This section
takes a deadline in that order: how it is stated, how its being missed is learned, how
much later a party that must react may act, and what holds an authority itself to a
time.

### A deadline runs from an instant its authority recorded

A deadline is an instant on its authority's clock. Parties that share no clock state it
as a duration from an anchor event, which asks of their clocks only that they run at
nearly the same rate, where an absolute instant asks that they agree. The duration runs
from an anchor the authority itself recorded. For each deadline a design names the
anchor, who records it, and how every other party learns the recorded value. Where the
party that enforces a deadline must take the anchor from another party, the anchor is a
claim processed by the rules of [Claim admissibility](#claim-admissibility).

### A deadline states which side its boundary falls on

An event at the very instant of a deadline is on time or late by a stated rule, at a
stated precision, the same in every document and every component that checks it.
Established formats differ. The convention is therefore written, never assumed, and each
bound is named for the side it falls on, leaving nothing to assume: every decision that
compares an instant with a deadline states whether it admits what is before the deadline
or what is at or before it, and likewise what is after it or at or after it. A shop that
takes returns "within thirty days" says whether a return recorded at the last second of
the thirtieth day is in time, and its returns desk and its refund system give the same
answer.

### A decision's outcome is learned from its authority, after its deadline

A party that is not the authority over a decision only concludes what the resolution of
that decision was from the authority and only after that decision's deadline. A read
made earlier leaves room for an event the party has not seen, and a message the party
expected and did not receive shows nothing: it may have been lost, or the authority may
have acted without one. The shop cancels an unpaid order only after it has read the
processor, past the due time, and found no payment recorded by then.

### The party that must react has the later deadline

Where one party must act after seeing another's act, or its failure to act, the reacting
party's deadline is later than the other's by at least the worst-case time to observe
and to react: the read of the authority, the retries, the authority's own delay. A
complaint window that closes when the delivery deadline does leaves no time to complain
of a missed delivery. The margin is derived from stated worst cases, term by term, and
is not a round number chosen to feel safe. A party refuses an obligation whose remaining
time is already less than the margin, and turns to the authority before its own
deadline, not at it.

### Slow and gone look the same

No party can tell a counterparty that has stopped from one that is slow, nor a message
never sent from one not yet arrived. A timeout is therefore a decision, taken on the
clock of whoever decides, and it can be wrong. A timeout may delay a thing or end it;
the correctness of an act that cannot be undone never rests on a timeout having been
right.

### Every timeout resolves to an outcome stated in advance

What follows when a party says nothing by a deadline is written down before the deal.
Each party can then work out, from the records it holds, where it stands if the other
goes silent, and the answer does not change with how long the silence lasts.

### Silence never pays, and is not punished as a fault

The outcome on silence is chosen so that a party gains nothing by stalling that it could
not have had by acting. Silence is not, though, taken as proof of fault: an outage, a
lost key, and a tactic look alike. So the party still present can always proceed and
withdraw, and a penalty follows only a fault the records prove. Systems that rule
against whoever fails to answer in time buy speed with this, and are safe only where an
honest party cannot be made to miss the deadline.

### An authority's promise to act later is signed

Where an authority accepts a request and commits to act on it later, its acknowledgement
states what it will do and by when, is signed, and provided to the parties that
commitment is made to. The owed parties can then prove that the request was accepted
and, once the time has passed, that the authority failed to honour its commitment. A
repeat of the request returns the same promise.

## Evidence

Every authority decides from records: those it made itself, and those other parties show
it. *Evidence* is any record shown to an authority for a decision, whether or not the
matter is yet disputed. A design gives each authority the most solid evidence it can
have at the moment it must decide, so it settles in advance what each record will be
able to prove and who will be holding it. This section is about what evidence is; how a
dispute is ruled from it is the next section.

### A signed record is its signer's claim

A signature proves that its signer made a statement, and stops the signer from denying
it later. It does not prove the statement true, nor when a statement was made, and it
authorizes nothing by itself. A warehouse's signed note that a parcel left the dock
proves the warehouse said so; it is not the carrier's record of delivery and it does not
release the payment.

Each field in a signed statement gives one property and no other: a nonce gives
uniqueness, and only to a verifier that remembers it; a digest of a previous message
only proves the statement was signed after that digest was known to the signer, not that
the signer had the full message the digest was created from; a timestamp gives only the
signer's claim of time ([A timestamp is its source's
claim](#a-timestamp-is-its-sources-claim)).

A signed statement is read in the context of its protocol. Whatever an authority needs
in order to interpret a statement is included in both the protocol definition and in the
statement. The statement makes clear what protocol it relates to, what kind of statement
it is, and whom it is intended for. A shop's signed acknowledgement of a return shows
that it is an acknowledgement of a return, under the shop's returns procedure, to a
named customer for a named order. These usually travel as a message's metadata and not
in its body — for a web request, its method, address and path — and they are part of the
signed statement where the signature covers them.

### Sending is not proven; receipt is

A signature on a message proves who made it, and nothing about where it went. That the
message was received is proven only by the receiver's signed acknowledgement over the
digest of exactly what it received, or by the record of a third party that carried it;
that it was handed to a carrier is proven by the carrier's record, which says nothing of
arrival. That a message was sent, where the receiver denies receiving it, cannot be
proven at all: a sender that never sent and a receiver that pretends not to have
received look the same to everyone else. A receiver cannot be made to acknowledge. A
message whose receipt matters is therefore lodged with the authority that will decide
the matter, whose record of receipt both parties accept, and a notice counts as received
from the moment that authority made it available.

### Intent and outcome are separate records

A record that a party intends an effect is made when the intent forms, before the work,
and a record that the effect happened is made when it is proven. The two are kept apart
and neither stands in for the other. A warehouse records that it has accepted a return
when it agrees to one, and that the goods are back on the shelf when they are; only the
second makes the stock sellable again.

### A recorded fact is not undone by a later one

Once an authority has recorded a fact, a later event does not erase it. The later event
is recorded beside it, and is evidence about what followed. A customer's cancellation
that arrives after a missed delivery date does not turn the missed delivery into a
cancelled order.

### Evidence is kept as the exact bytes received, apart from current state

A record kept as evidence is kept as the bytes that were signed or received, immutable,
and apart from the working state derived from it. Working state is overwritten by each
refresh; evidence is not, and a re-serialized copy may no longer verify.

### The party a record protects keeps it

Each party keeps the records that protect it, from the moment it obtains them. A record
the other party would have to supply later is one that party can withhold, so no party's
protection rests on evidence only its counterparty holds.

### A record is verified as of the time it claims

A record read as evidence is verified against the key that was valid at the instant the
record claims, not against today's key or today's freshness window. The check is only as
good as that claimed instant: whoever holds a retired key can sign a record backdated
into the key's validity, so a retired key stays trusted no longer than records under it
must still be accepted.

Evidence that must outlive the key that signed it is given, while the key is still
valid, an authority's receipt that it existed then ([Before and after are proven in
different ways](#before-and-after-are-proven-in-different-ways)). The party the record
protects verifies the record when it first receives it, while it can still refuse,
obtains the receipt then, and keeps with it whatever is needed to check the key's
validity at that time. With the receipt, the record stays good after the key is retired;
without it, a record under a retired key proves nothing about when it was signed, and a
receipt taken after the key expired adds nothing.

## Dispute adjudication

A *dispute* is a disagreement between parties over a decision already made or an
obligation already owed. It is decided as every other matter is, by an authority, and
what that authority decides on a disputed matter is a *ruling*. The dispute authority
rules from the evidence the parties and the other authorities provide. This section is
about how a ruling is reached from that evidence.

### Any party can invoke the dispute authority alone

A dispute authority can be invoked by any party without the others, and nothing a
counterparty does after a ruling worsens the result.

Where a claim takes effect unless it is disputed within a window, the party that would
dispute it has the time to do so ([The party that must react has the later
deadline](#the-party-that-must-react-has-the-later-deadline)) and already holds the
evidence it needs ([The party a record protects keeps
it](#the-party-a-record-protects-keeps-it)).

### A ruling is bounded in time where records decide it, and in cost where they do not

How long a ruling takes depends on what it needs. A ruling that follows from records
alone, an authority's own record or a statement against interest, needs nothing weighed,
and the dispute authority states a bound on it. A ruling that needs evidence weighed has
no honest bound. A bound needs an outcome for the dispute that misses it; that outcome
is a ruling nobody reached; and a party it favours can bring it about, by stalling or by
filing more disputes than the authority can hear. For such a ruling a design bounds what
the wait costs, not the wait: it states what is held while the dispute is open and for
how long at most, lets what is not in dispute settle, and leaves neither party a gain
from the delay. A deadline with a default outcome becomes safe for weighed rulings only
once opening a dispute has a cost ([A move that is cheap to make and costly to suffer is
priced, or its abuse is
bounded](#a-move-that-is-cheap-to-make-and-costly-to-suffer-is-priced-or-its-abuse-is-bounded)).
A design therefore moves as many disputes as it can into the first kind ([Each fact a
dispute turns on has a record that decides
it](#each-fact-a-dispute-turns-on-has-a-record-that-decides-it)).

### The dispute authority judges evidence as any party judges a claim

The dispute authority evaluates evidence from each party using the criteria from [Claim
admissibility](#claim-admissibility). This includes evidence from other authorities.
Where the claims of statements are not accepted as fact their evidence is weighed.

### Each fact a dispute turns on has a record that decides it

The kinds of dispute a deal can give rise to are listed before the deal is made. For
each kind the design states the facts it turns on and, for each fact, the record that
decides it, preferring an authority's or an independent party's record to either party's
own. It states which party must produce which record: the burden sits with the party
that controls the record. And it states what is concluded when a record is missing; a
missing record counts against a party only where that party had a stated duty to keep
it. A record decides only what its maker measured — a carrier's scan shows that a parcel
reached a postcode, not who took it in — and is not stretched to the fact beside it. A
fact for which no deciding record exists is left to judgement, and the design says so.

### Cheating that cannot be prevented leaves proof

Where a design cannot stop a party from cheating, it arranges that the cheating can be
proven: the records the cheat must produce, set beside those it cannot suppress,
contradict one another in a way anyone can check. Proof of this kind never falls on a
party that merely stopped. A party that has not answered is *suspected*, and clears
itself by answering; only a signed contradiction *exposes* a party.

## Enforcement

A ruling changes nothing by being made. It takes effect through what the dispute
authority can reach, and this section is about what stands behind a ruling and what
restrains a party where a ruling cannot.

### A ruling reaches only what its authority has jurisdiction over

The effects of a ruling are only enforceable against what a dispute authority has
jurisdiction over. For a penalty to be meaningful, funds must be held through every
window in which a claim against that party can arise. For a penalty larger than escrowed
funds to be meaningful, the party the ruling would be against must have something else
at stake, and the design states plainly what that is and how it is used as collateral.

### What no ruling could restore is kept small

Where a loss could not be put right by any ruling — nothing is held against it, or it
cannot be undone — a design bounds the loss in advance, by dividing the commitment into
steps each small enough to lose. A service paid for by the period exposes the customer
to one period's fee and the shop to one period's service. The period is the exposure,
and a shorter period buys less exposure with more overhead.

### A move that is cheap to make and costly to suffer is priced, or its abuse is bounded

For each move a party can make alone — filing a dispute, publishing an offer, stalling,
withholding — a design sets what the move costs its maker beside what it costs the other
parties. A move that is cheap to make and costly to suffer is given a cost. Where a
design gives it none, it says so plainly and bounds the harm another way, such as by
limiting who may take part.

## Questions a design answers

A design that crosses a boundary between parties answers these in its own document, for
each decision on which the parties' information could differ.

1. Who is the authority, and what lets it make its answer stick?
2. What does every other party hold: an advisory value, a copy, or evidence?
3. For each input the authority takes from another party: is it derived, verified
   against which record, accepted because a lie costs only the sender, bounded, or
   refused?
4. If the decision depends on time: whose clock decides, which instant is recorded and
   by whom, and what does a retry return?
5. If it depends on order: is the order one authority's sequence or an order between
   parties, and what carries the derivation that proves it?
6. What record does each party keep, what does it prove, and to whom?
7. What does each party hold if another lies, and if another stops, at each step?
8. For each deadline: what is its anchor and who recorded it, which side does its
   boundary fall on, and is the deadline of the party that must react later by a stated
   margin?
9. For each commitment: what can each party lose that no ruling could restore?
10. Can each party invoke the dispute authority without the other?
11. For each kind of dispute: which facts decide it, which record decides each fact, who
    must produce it, and what is concluded when it is missing?
12. What follows from silence at each deadline, and does silence ever leave a party
    better off than acting?
13. In each potential dispute, what does each party stand to lose that a dispute
    authority can enforce?
