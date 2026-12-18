## ADDED Requirements

### Requirement: Publication approval is kit-owned

The publication approval store, the gate a publication cycle applies before publishing a
new listing or applying a changed term of sale, the administrator routes that record and
list approvals, and the `awaiting_approval` status entries MUST be owned by the
storefront-side capacity and publication kit. A composing domain MUST contribute only a
hook returning a candidate's identity-and-terms document and its terms digest, built from
the domain's own listing comparison, and the same document for a listing's approved terms
less the settlement options the storefront now rules out, classifying the mechanism of
each approved option on its own as kept, ruled out or unknown from the storefront's
configuration and the mechanism's readiness, and MUST NOT keep an approval record,
withdrawal epoch, gate, or route of its own. The kit MUST NOT read the document's fields. The lifecycle pause and a
listing's pause MUST NOT carry approval.

#### Scenario: Both compute storefronts gate through the kit

- **WHEN** the VM and bare-metal storefronts run in `operator` mode
- **THEN** each storefront's cycle asks the kit's gate before publishing a new listing or applying a changed term, and each domain supplies only its digest hook

#### Scenario: A held storefront restarts

- **WHEN** a storefront in `operator` mode whose lifecycle loops were paused restarts
- **THEN** its loops resume as the loop pause requires, and the kit's gate still withholds every candidate without an approval
