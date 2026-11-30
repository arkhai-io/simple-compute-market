## MODIFIED Requirements

### Requirement: Storefront deal controls are kit-owned route services

The storefront's deal controls MUST be framework-free route services in the kit that
composes or owns the mechanism each exposes, bound by every storefront behind its own
authentication: the stage-event read, evaluate-negotiate, and force-accept (storefront
kit); settle verify, evaluate-settle, and settle wait (settlement runtime kit); and admin
reserve and the capacity-released callback (capacity and publication kit).
Evaluate-negotiate MUST call the negotiation runtime's opening preview and force-accept
its administrative acceptance; neither may record negotiation state through any other
path. Evaluate-settle MUST call a per-domain fulfillment-preview hook. Evaluate-negotiate,
evaluate-settle, and settle verify MUST make no durable write. Wire paths and canonical
client methods MUST be the same for every domain that binds a control. A storefront MUST NOT carry a domain-local
implementation of a control it binds. The stage-event read's route service MUST answer
one page of the log and MUST NOT serve an event stream: it MUST refuse, with 400 after
admission and before reading the log, a request whose `stream` parameter is other than
`false`, and MUST choose the page from the signed query alone, reading no request header.
Force-accept MUST answer a listing-source refusal as every negotiation route does: 409
for a declared mismatch or taken capacity, 503 for a source that cannot be confirmed.

#### Scenario: A storefront previews settlement

- **WHEN** an administrator requests evaluate-settle for an escrow on a VM or bare-metal
  storefront
- **THEN** the settlement runtime returns the domain's fulfillment preview without
  reserving, scheduling, or persisting anything

#### Scenario: A domain gains a control

- **WHEN** a storefront that lacked a deal control needs it
- **THEN** it binds the kit route service and reaches it through the canonical client
  method every other domain uses

#### Scenario: An event read carries a parameter the signature does not bind

- **WHEN** an intermediary adds, removes or changes a query parameter of an
  administrator's signed stage-event read
- **THEN** every storefront refuses it as an invalid proof, 401, before reading the log

#### Scenario: An event read asks for a stream

- **WHEN** an administrator's signed stage-event read carries `stream=true`
- **THEN** every storefront refuses it with a signed 400 before reading the log

#### Scenario: An event read carries a Last-Event-ID header

- **WHEN** an administrator's signed stage-event read carries `since_id=40` and a
  `Last-Event-ID: 90` header
- **THEN** every storefront answers the page of events after event 40
