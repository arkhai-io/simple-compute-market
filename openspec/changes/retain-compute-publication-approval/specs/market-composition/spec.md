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
narrowed terms; and a reopen at a listing's stored terms. It MUST NOT keep an approval
record, withdrawal epoch, gate decision, or route of its own. The kit MUST NOT read the
document's fields. The kit's store MUST raise a key's withdrawal epoch before the
domain's listing write it accompanies commits, or in the same transaction. The lifecycle
pause and a listing's pause MUST NOT carry approval.

#### Scenario: Both compute storefronts gate through the kit

- **WHEN** the VM and bare-metal storefronts run in `operator` mode
- **THEN** each storefront's publish, reconcile and refusal paths ask the kit's gate before publishing a new listing or applying a changed term, and each domain supplies only its terms hook, its narrowed write and its reopen at stored terms

#### Scenario: A held storefront restarts

- **WHEN** a storefront in `operator` mode whose lifecycle loops were paused restarts
- **THEN** its loops resume as the loop pause requires, and the kit's gate still withholds every candidate without an approval
