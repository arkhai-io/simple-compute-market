# Mediation lane double

An HTTPS double of an `arkhai.mediation.v1` dispute authority, run beside the
payments double in every end-to-end lane. It reproduces the authority's API
mechanics against the mediation kit's vendored contract and takes every decision
the authority would make from a rule a scenario installs, the way mock
provisioning takes a job's outcome. It never re-implements the authority's
decision logic. It is a lane collaborator: it imports the mediation and payments
kits and the lane doubles' control contract, and nothing imports it.

## What it serves

The authority's routes, validated against the vendored contract and, but for the
public description, authenticated by bearer token:

- `POST /cases` files a case under an `Idempotency-Key`. The double reads the
  transaction's signed snapshot from the payments double as the authority's own
  account, refuses a filer who is neither party (`filer_not_party`) and an
  Agreement whose JCS SHA-256 is not the receipt's `deal`
  (`agreement_hash_mismatch`), each a `rejected` filing that reserves no case,
  extends nothing and makes the Agreement known to no reader, and sends `extend`
  for each part. A part payments extends is reported `held` with its
  extension's event sequence. Only payments' nothing-held refusal,
  `hold_not_extendable`, reports a part `not_held`, its reason read from the part's
  signed amounts: `paid_out` when any money was released, otherwise `reversed` when
  any was reversed or refunded, otherwise `nothing_held`. Any other refusal, and
  any transport failure, answers the filing `error` with `protection_incomplete`,
  and a retry under the same key completes it. A case whose every part is not held
  is dismissed with `nothing_held`, as the contract dismisses one automatically.
  A `delivery_end` claim whose end the double's time has not reached is refused
  `400 invalid_request` before anything is kept under its key, so the identical
  request files once that time comes.
  The filed entry records the filing as sent, then the authority's own evidence item,
  of kind `arkhai.mediation.mapping.v1`: the payment terms the filed Agreement maps to,
  as the contract's vectors map them, or the first term it does not state or states
  unreadably; which of several the authority names is not published.
- `POST /append` records evidence from either party, and concurrence only from the
  payee (`mandate.to`); a closed case refuses an append.
- `GET /cases/{case_ref}` answers a party with the case.
- `GET /record` pages the signed per-Agreement record after a cursor. An Agreement
  is known from its first filing the double admits, so a party reading one with no case gets an
  empty page; an unknown Agreement and a reader who is no party get the same
  `404 invalid_request`.
- `GET /respondent` lists the open cases a party did not file and has not
  answered with an append, in filing order.
- `GET /` answers anyone, whatever the token, with the authority's public
  description: its identity, its rule systems and default, and what it advertises,
  from the fixture. Only a transport fault reaches it.
- An exact retry under the same key returns the original answer; the same key with
  another request answers `idempotency_conflict`. A filing left
  `protection_incomplete` keeps its case reference under its key, bound to that
  filing, so its retry re-sends the same extends and another filing under the key
  is a conflict.

Records are signed with the fixture's record key and dated by the double's time
(see "Controls and time").

## What a rule decides

A rule (`POST /test/rules`) matches a call's `operation` (`file`, `append`,
`case`, `record`, `respondent`), its case's `filer` (`payer` or `payee`), its
claim's `kind` and `cause`, and its `transaction`, and takes one action:

- a refusal with a published mediation error code, on any operation, for a call
  past authentication, validation and the party and case checks;
- a filing answer, `pending`, `error` or `rejected`, given in place of filing and
  not remembered under its key, so a retry once the rule is gone files for real (a
  `pending` answer's case reference is the one that filing then takes);
- a ruling `{basis, delivery_end, effects, close}`, with an optional
  `delivery_end_at`, for the case a matching filing
  or append reaches; one of basis `adjudicator` also states the `adjudicator`
  `{id, key}` its ruled entries carry, and one of any other basis states none;
- a transport fault, *drop after commit* or *unavailable* (`match: {}`).

A rule that could never act is refused at install: a match value no call can have
(a `filer` or `cause` other than `payer` or `payee`, a `kind` other than
`delivery_end` or `effects`, a `transaction` that is no transaction id), a filing
answer on any operation but `file`, a ruling on any but `file` or `append`, and a
`record` or `respondent` read matched on anything but its operation, since such a
read names no case. A rule whose action a call's operation cannot take is passed
over for that call.

A ruling is recorded in the signed record with its effects `prepared`, then each
effect is applied, in order, as payment events carrying the case reference and the
effect's id, `<case_ref>:<ruling>:<n>`, under keys stable within the Agreement:

- a `reverse` is one reverse event of its part and amount;
- a `stop` is one stop event from the double's own account, which payments takes
  through the part's `chosen` stop entry, carrying the ruling's partial-period
  treatment; a stop time not yet reached is requested as it is, and one already
  passed is sent as a stop now, since payments never backdates a stop. Once
  payments has accepted and recorded that stop, the earnings beyond what a stop
  at the ruling's time would have earned under that treatment — the periods
  completed by then at the receipt's period price, and the started period's
  share — less what earlier reversals of the part returned, a penalty's
  excepted, are reversed to the payer, as far as the part still holds them, as
  one reverse event carrying the stop's id, under a key beneath the stop's; none
  is sent when nothing is beyond it. It is derived once and kept. A part an
  earlier case stopped answers a later case's stop with the stop it holds, so a
  revision ending earlier reverses only the earnings between its end and what
  the earlier rulings left, as the authority's published revision traces net
  them. Earlier reversals are netted by amount, not by which earnings each
  returned, where the authority reconstructs each reversal's offsets;
- a `penalty` is reversals of the earned amounts the transaction's parts still
  hold, read once every earlier effect is applied: part by part in mandate order,
  up to the penalty and no further than what is held, each under a key beneath
  its effect's, so a penalty larger than the holdings reverses exactly them.

An effect's events are kept once built, so a resend after a lost answer or a later
event's failure is the same request, and payments answers one it already took with
the event it stored. Only when payments refuses an effect's first event, which no
earlier send delivered, is the effect built afresh when resumed: payments took none
of it, so a stop time passed meanwhile is then a stop now.
Case references carry a prefix unique to the process, so a restarted double never
reuses a request id the payments double already answered. A ruling stopped
part-way stays recorded as its ruled entry left it, its unapplied effects
`prepared`. A ruling carrying an `award` is refused (see "Deviation from its
producer"). A delivery end is recorded as applied with the ruling, since it is read from the
record and never sent to payments, at the instant the ruling states as its
`delivery_end_at`, as a mechanical ruling states the end its claim names, or at the
ruling's time where it states none. With `close`, the case's own extensions are
lifted and the case closes with every effect `applied`; without it, a second
ruled entry attests the effects applied, when the first left any `prepared`, and
the case stays open. A rule's `pause_before_effects` holds the ruling before any
effect, its delivery end included, until the rule is resumed (`POST /test/rules/{id}/resume`):
the ruled entry then records the delivery end `prepared`. The marketplace's
watch records an end from a delivery-end effect whatever its applied state, so
the gate holds the delivery end only in this double's record, and a scenario
steps no storefront servicing while a ruling waits at its gate. A payments failure, a refusal or a lost
answer alike, stops the application where it is, the case `applying` and waiting
on its rule; resuming the rule continues it without applying an effect twice.

A decision made outside any rule (`POST /test/cases/{case_ref}/decide`) rules an
open case in the same shape, on the basis it states: an operator's, or an
adjudicator's. Repeating the ruling a case is applying continues it, past its gate
or from where payments stopped it, whether or not its rule is still installed;
another ruling there is `422 invalid_request`. `POST /test/cases/{case_ref}/close`
closes an open case without a ruling once its extensions are lifted, answering
`502 payments_unavailable` when payments does not lift them. A case applying a
ruling is refused, `409 case_applying`, and keeps its extensions: the contract's
closed entry is final only once every effect is applied and the case's
extensions are lifted, and it has no state for an abandoned effect. Resuming the
rule or repeating the ruling completes the application.

## Deviation from its producer

With no matching rule nothing is ever ruled: a case is filed, its parts are
protected, appends are recorded, and a case with nothing held is dismissed. A
`delivery_end` claim that a payee files, or concurs in, which the authority would
rule mechanically, is ruled only when a rule says so. The rule systems its
description lists are the fixture's: their chains describe and rule nothing, no
case is assigned to one, and a programmed ruling is held to none of them, so an
adjudicator's id and key are the scenario's to state as the fixture does. The double
verifies the filed Agreement's binding to its payment, the authority's admission rule,
but no concurrence signature or mechanical guard, which are the marketplace's
verification and the authority's decision logic; the mediation kit proves the
marketplace's own verification against the producer's vectors. The mapping it records
with a filing compares no payment part with the Agreement's terms, so it never states
a mismatch, where the authority states each one. Which effects a ruling carries is the
scenario's: the double executes the `reverse`, `stop` and `penalty` effects a rule or
a decision programs, and computes no ruling.
Like the authority's, a `stop` whose time has passed brings its own reversal of the
earnings since. A ruling's stated delivery end, `delivery_end_at`, is recorded as
given, even one later than the ruling's time, which the producer documents none
of; no scenario programs one. An `award` is not executable on `arkhai.payments.v1`, as the
contract states, so a rule or a decision carrying one is refused,
`422 invalid_request`, and nothing is installed or ruled.
To know which party files before the app runs, so that a rule naming the filer can
drop a filing's response, the fault classifier reads an unseen transaction's
parties from payments. The transport-fault middleware runs the classifier on a
worker thread, so the control and health routes keep answering while that read
waits.

## What its results establish

A lane result against the double proves the marketplace's filing, answering,
observation, end service and display of a ruling over the authority's real
mechanics: authentication, idempotency, the signed record and its cursors,
protection by real extensions at the payments double, and the effects of a ruling
reaching payments. It establishes nothing about a remedy's arithmetic, which stays
qualified by the producer's ruling traces, nor about a hosted authority's
availability or policy.

## Controls and time

The lane doubles' control routes, from `tools/lane-double-controls`, under
`/test/` on the API port and authenticated by the fixture's control token: rules
with their matched and waiting counts, resume, decide, close, the case listing by
transaction, the time control, and status, which reports the time and the
SHA-256 of each installed contract resource. Control routes and `/health` are
never faulted.

The double reads one time source, the time component's
([`tools/injected-time`](../injected-time/README.md)), installed from
`MEDIATION_LANE_DOUBLE_TIME_SOURCE`: `"wall"` by default, `"injected"` in a lane
whose every party shares one time the scenario sets; any other value refuses
startup, naming it. Under injected time the instant holds until
`POST /test/time {"now": <Unix seconds>}` sets it forward, refusing an earlier
instant `409 time_moves_forward` and any other body `422 invalid_time`; status
reports `{"source": "injected", "now": …}`, or `{"source": "wall"}` for a
wall-time double, which serves no time route.

## Fixtures

`fixtures/authority.toml` holds, as public development values never for a public
network: the authority's identity (origin `https://mediation-double:8443`, account
`00000000-0000-4000-8000-0000000000d1`, and the record key its committed seed
yields, which the double checks at start), its description's contact, default rule
system (`default`, whose chain is empty) and rule systems, among them the one the
lanes' registries recommend (`mechanical-and-contested`: the mechanical rules with
revisions, then the `contested-payer-end` adjudicator), the buyer's and seller's
tokens by their payments accounts, the authority account's token at the payments double, and the
control token.

## Running it

The image (`make build-mediation-lane-double` in `tools/`, or the root's
`make build-tools`) carries the
fixture, the lane CA and its `mediation-double` leaf, and the leaf key its build
generates, and reaches the payments double at `https://payments-double:8443` under
the lane CA. Outside the image, `MEDIATION_LANE_DOUBLE_FIXTURES`,
`MEDIATION_LANE_DOUBLE_TLS` (a directory holding `double.pem`, `double.key.pem` and
`lane-ca.pem`), `MEDIATION_LANE_DOUBLE_PAYMENTS_URL`, `MEDIATION_LANE_DOUBLE_HOST`
and `MEDIATION_LANE_DOUBLE_PORT` say where to find them; then
`python -m mediation_lane_double`. The image reads
`MEDIATION_LANE_DOUBLE_TIME_SOURCE` too.

`make test` runs the unit and application integration suite: the kit's real
`MediationClient` against the app in process, with the payments kit's
`FakePaymentsClient` over its shared engine as the payments peer and one injected
time for both, and the transport faults under uvicorn on loopback.
