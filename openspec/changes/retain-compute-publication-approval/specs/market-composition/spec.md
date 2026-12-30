## ADDED Requirements

### Requirement: Publication approval is kit-owned

The publication approval store and each derivation key's withdrawal epoch, the gate's
decision whether a publication cycle may publish a new listing or apply a changed term
of sale, the administrator routes that record and list approvals, and the
`awaiting_approval` status entries MUST be owned by the storefront-side capacity and
publication kit. What a cycle derives, writes, closes and reopens remains the composing
domain's candidate reconciliation policy under the kit-owned capacity and publication
lifecycle, so the gate MUST be a kit operation that the domain's own paths call: its
new-listing path before it persists a candidate no listing holds, its reconcile path
after its comparison and before it writes, refreshes or reopens, and its refusal path
through the kit's handling of a refused candidate. The gate MUST answer apply, hold at
the approved terms, or narrow to the approved terms less the settlement options the
storefront rules out.

A composing domain MUST contribute exactly these to publication approval: a hook
returning a candidate's identity-and-terms document and its terms digest, built from the
domain's own listing comparison, and the same document for a listing's approved terms
less the options the storefront now rules out, classifying every approved option on its
own from the storefront's configuration and its mechanism's readiness; a write of those
narrowed terms; the wiring of the kit's judgement into the negotiation runtime's
acceptance guard and into its resume and reopen paths; a reopen at a listing's stored terms; whether a refused candidate's seller
is proven to have removed every settlement choice, answered by the one clause resolver the
compute storefronts share; the same proof for one stored listing, from the held site
projection, stored override and configuration, with no site or registry call; and whether a stored listing is withheld from registries. It
MUST NOT keep an approval
record, withdrawal epoch, gate decision, or route of its own. The kit MUST NOT read the
document's fields. The kit's store MUST raise a key's withdrawal epoch before the
domain's listing write it accompanies commits, or in the same transaction. The kit's store
MUST compare the epoch an approval names with the key's current one in the transaction
that records it. The comparison of accepted payloads in convergence, the turn each
listing's registry sends take, and the records written before and after them in `operator`
mode MUST be the kit's too, one turn per listing for the process whatever runtime a
storefront builds, so no domain orders or repairs its own sends. The kit MUST likewise
own the per-listing lock under which local publication state is checked and written, the
retained record of legacy registry acceptances, and the judgement of current permissions
acceptance and resume ask for. The document a send carries and the one convergence
compares MUST come from one core storefront builder. The lifecycle
pause and a listing's pause MUST NOT carry approval.

#### Scenario: Both compute storefronts gate through the kit

- **WHEN** the VM and bare-metal storefronts run in `operator` mode
- **THEN** each storefront's publish, reconcile and refusal paths ask the kit's gate before publishing a new listing or applying a changed term, and each domain supplies only its terms hook, its narrowed write, its reopen at stored terms, whether every settlement choice was removed, and whether a listing is withheld

#### Scenario: Two paths send one listing at once

- **WHEN** a seller's resume and a publication cycle of either compute storefront, in `operator` mode, each publish one listing at the same time through runtimes of their own
- **THEN** the kit makes one send after the other is recorded, and the later one carries the listing's terms as then stored

#### Scenario: A held storefront restarts

- **WHEN** a storefront in `operator` mode whose lifecycle loops were paused restarts
- **THEN** its loops resume as the loop pause requires, and the kit's gate still withholds every candidate without an approval

### Requirement: Acceptance is guarded at the negotiation runtime's chokepoint

The negotiation runtime MUST accept an optional domain guard and, when one is supplied,
MUST hold it around every acceptance it records, from before the first durable write of
the acceptance until the agreed terms are recorded, and MUST NOT place a hold or call
any service while holding it. It MUST tell the guard whether the acceptance is of the
thread's opening. A refusal by the guard MUST record nothing of the
acceptance. The kit MUST NOT require a domain to supply one.

#### Scenario: Every acceptance passes the guard

- **WHEN** a domain supplies a guard that refuses a listing
- **THEN** an accepted opening, an accepted counter, a buyer's accept and a force-accept on it each record no accepted message and no agreed terms

#### Scenario: A domain supplies no guard

- **WHEN** a storefront in `automatic` mode, or the API-credit storefront, accepts a negotiation
- **THEN** the acceptance proceeds as it does without a guard
