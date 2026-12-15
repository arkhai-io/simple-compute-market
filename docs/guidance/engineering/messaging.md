---
tags: [engineering, messaging]
---

# Messaging

How services sign, verify, and keep the messages they exchange: who signs, what a
receiver trusts, the format a signature takes and what it covers, which fields a
message carries, how a reader treats a report that is empty or absent, and how a
message holding a secret or kept as evidence is stored.
How a service's events reach other services is [Eventing](eventing.md).

## Messages are signed in both directions

A request from one service to another is signed by its sender, and the response by
the service that answers it. Each party can then prove what the other sent: an
unsigned request lets anyone who reaches the service act as a caller, an unsigned
response lets anyone on the path answer for the service, and a signature on one side
only leaves the other side's statements deniable.

## Trust comes from configured public keys

A receiver accepts a message because it verifies under a public key — a principal —
that the receiver's own configuration names for the sender, and for no other reason:
never because of what the payload says about its sender, a bearer token it carries,
or the sender's access to a signing service. A payload's claim is whatever its
sender wrote; a bearer token proves only possession, and whoever has seen it can
present it; access to a signer lets whoever holds it sign anything. A configured key
changes only when the receiver's configuration does.

## Who signed is authenticated apart from what a signer may do

Authenticating who signed a message and deciding what that signer may do are two
steps, taken in that order and in different places. Who signed — the signer's key,
and any identity a credential the message carries binds to that key — is established
once, the same way for every operation and every service, before any operation's own
code runs, and a credential that fails is refused there. What the authenticated
signer may do is each operation's own policy over what was established, and a
credential grants nothing by itself. Kept together, each operation verifies
credentials its own way, a credential is honoured on one operation and ignored on
another, and adding a grant means touching authentication. A document service, for
example, verifies a user's signed identity token on every request alike; whether that
user may edit a document is the edit operation's decision, made from the verified
identity, and a read that needs no identity still refuses a forged token.
The party a request acts as is the one its authentication established: a field of
the body naming a user, an account, or a seller names what the request is about,
never who is asking.

## A standard signature format over a bespoke frame

Messages are signed in a standard format — over HTTP, HTTP Message Signatures
(RFC 9421) with the body hashed into a `Content-Digest` field (RFC 9530) — rather than
in a frame of the system's own. Callers in other languages and outside the
repository then sign and verify with existing implementations, and the format binds
a response to its request in the standard way; a bespoke frame is one every caller
reimplements, and the copies drift apart
([Prefer an existing library](implementation.md#prefer-an-existing-library)).

## The audience is signed

What a sender signs names the recipient it intends, and a receiver accepts only a
message that names it. A message whose recipient is unsigned, captured on its way to
one service, is accepted by any other service that trusts the same sender. A request
to a service names it by the public keys the sender would accept the answer from, so
a rotation of the service's key needs no step of its own; a one-way delivery to an
endpoint known only by its address names that address.

## Each response is bound to its request

A response's signature covers the identity of the request it answers — its method,
its operation, the resource it targets, and its request identity — so a signed
response cannot be presented as the answer to another request. A billing service's
signed answer that one invoice is paid, for example, cannot be replayed to a caller
asking about another invoice, or about the same invoice in a later request.

## Every refusal of an identified request is signed

When a request carries a request identity, every answer to it is signed and bound to
it, a refusal included: no route serving the path, an operation that does not match
the route, an audience that does not name the receiver. A caller that verifies its
answers cannot tell an unsigned refusal from one forged on the path to make it give
up or retry. Only a request carrying no request identity, which gives an answer
nothing to bind to, is refused unsigned.

## A timestamp is checked within a tolerance

A message's timestamp is its sender's claim, never a fact the receiver relies on. The
receiver checks it against its own clock, read from its one time source
([One time source per process](implementation.md#one-time-source-per-process)), and
refuses a message outside a stated tolerance. The tolerance bounds how long a
captured message can be presented again and how long a receiver remembers the
requests it has seen.

## A secret is stripped before the message is kept

A message carrying a secret — a password, a key, a credential — is never stored or
logged as it stands: the secret is stripped before any persistence, whether a log
line, an audit copy, or a record kept to recognise a repeat, which keeps a hash or a
redacted copy instead. A stored copy outlives the secret's rotation and is read by
more people, for longer, than the secret was meant to reach.

## The signature covers every input that changes behaviour

A signature covers every request input that changes what the receiver does: the
method, the target, the query string, each header field the receiver acts on, and
the body by its digest. The query string is included because it carries a read's
filters and paging; left unsigned, an intermediary can change them and the answer
still verifies. The receiver verifies the query string exactly as it received it,
never a re-encoding, and the sender sends exactly the string it signed.

## A message's kind fixes which fields it carries

Each kind of message carries exactly the fields some message of that kind needs. A
field no message of the kind needs, to act on it or to verify it, is left out rather
than filled with a placeholder; a field some message of the kind needs is always
present, even where in one message its value repeats another's. Presence is fixed by
the kind of message, which sender and receiver know before it is sent, and never by
the values in one message. A receiver that judged presence by values could be led to
skip a check by a sender leaving a field out, and a fixed set of fields per kind is
what lets a format accept one spelling of each message. An operation on one order,
for example, always names the order; a list of orders never carries an empty order
field.

## An empty report is a statement, and an absent one is not

A field that reports what its sender checked — a list of problems, a set of
warnings — is read in three states, never two. Present and empty, the sender checked
and found nothing. Absent, the sender stated nothing
([Omission states no commitment](adversarial-design.md#omission-states-no-commitment)),
and a reader showing the report says it is not reported rather than showing it as
empty. Present but not of the field's declared shape, `null` included, is a broken
message, refused naming the field and never read as either of the others. A reader
that takes an absent report as empty tells its user nothing is wrong about a sender
that never looked. A kind of message that carries the report declares it required, so
absence means a sender that does not carry it at all; a field that reports no
finding, such as a label, may take a default.

## Values travel in canonical units

A value is stored and exchanged in one canonical unit — a duration in seconds, an
instant as a UTC timestamp, an amount as exact decimal text in its asset — and the
units a person thinks in, months or weeks, a local time zone, a rounded price, are a
client's presentation. A message carrying `{count, unit}`, or a unit a person chose,
can be compared with nothing on the other side without a conversion each receiver
writes for itself, and a conversion of calendar units such as months is ambiguous. A
service that compares a requested term with what it offers needs both in the same
unit; an interface asking how long a booking runs states it in seconds, and the form
that asks the person shows months and converts.

## A message kept as evidence is a record of its signed values

A signed message kept as evidence, for a third party to verify later, is stored as a
record of its signed values — the format, the signer's key, the signing time, every
covered value, and the signature — readable as data, beside the exact bytes of its
body. It is not stored in its transport form, as the header fields it arrived in. A
reader learns who signed and when without parsing a signature format, the record
rebuilds the exact signed content because the format accepts one spelling of each
value, and the body's bytes are kept because its digest is of the bytes sent, from
which the verifier computes it rather than reading a stored one.
