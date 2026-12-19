---
tags: [engineering, documentation]
---

# Documentation

What a permanent document says, which kind of material it holds, where the history
of its changes is kept, and what its citations must do. A permanent document is one
a repository keeps as the description of its system, its rules, or its procedures —
a specification, an architecture reference, a guide, a handbook — as against a
record of one piece of work.

## Permanent documents describe the current state

Permanent documentation and guidance describe the system they apply to, declaratively
and in the present, and read as timeless even while they change constantly. They
describe the current state rather than announcing completion or recounting how the
system came to be, and no wording is relative to a migration, a reorganization, or a
planned change: not "now", "no longer", "moved from", or "will be". A document that
is wrong is corrected in place.

## A document holds one kind of material

A repository's permanent documents hold three kinds of material, and each document
holds one. A statement is placed by what would make it wrong:

- **A description of the system** — wrong if the system were otherwise. It takes two
  forms, each in documents of its own:
  - **The contract** — what a component promises whoever relies on it, a caller, an
    operator or a consuming component: its operations, states, identifiers, errors,
    defaults and refusals, each with a case that shows it holds. It is normative: where
    the system differs from it, the system is wrong.
  - **The explanation** — what the system is and why: its shape, the authorities over
    its state, its vocabulary, its flows, its topology, and the reasons its boundaries
    are where they are. Everyone who works on the system reads it, so it is
    written once, as narrative, and links the contract rather than restating it.
- **Rules for work** — what a change must produce or satisfy, wrong if a change's
  code, tests or documents were otherwise. Each is stated once, in a document of
  rules, linking the description it rests on.
- **Procedures** — what a person does or types: deploying, releasing, recovering.
  They are kept in handbooks, apart from the description and the rules,
  each whole, rather than cut into the rules each step touches.

The rules and procedures that rest on a description link it rather than repeat it.
For example, "the billing service refuses a ledger write from any other service" is
its contract; "the billing service owns the ledger, so one service orders every
write to it" explains it; "a new service reads the ledger only through the billing
service's API" is a rule; "to rebuild the ledger after a restore, stop the billing
service and run its replay command" is a procedure, kept in the operator's handbook.

A procedure may repeat a setting's name, an example in the form its reader writes,
and a value one of its steps computes with, each linking the configuration reference,
the description of the settings a component accepts. The reference gives the
settings' types, defaults, precedence and refusals, citing the contract that owns the
behaviour a reader observes; the handbook owns the procedure and its steps, and the
reference links it rather than restating them.

## Provenance lives in version control

The history of a change — who made it and why it was made, the alternatives
considered, and the review discussion — is the version control history's and its
pull requests', not a permanent document's.

A permanent document may still say why the system is as it is, naming an option the
system does not take where that explains a property it keeps. It states this as a
fact about the system as it stands — "a lock inside the directory would be deleted
with it, so the lock sits beside it" — never as a record of the decision: not "X was
rejected", "X was considered", or "we chose".

## Specifications, guidance, the architecture description and handbooks name no change

A specification, a repository's guidance, its description of its system and its
handbooks describe what the system is, what work on it must satisfy, and how it is
run, all of which outlive any change to it, so none of them points at a change: not at
one in progress, whose directory is gone once it merges, and not at one archived,
which a repository prunes once nothing active needs it. Each states a limit or a gap
as a fact about the system, and a gap that needs work is recorded where the repository
tracks its work. A specification may cite other specifications. The capabilities
whose subject is the change process itself may name the change index and the changes'
directory, which they govern. The directory as a whole, as where proposed work sits,
may be named anywhere.

## Citations resolve

Every path a permanent document cites exists on the branch that cites it. A
permanent document describing behaviour its branch does not implement is not a
harmless forward reference: it is how work from another branch, or from an earlier
plan, gets treated as inherited without anyone deciding to inherit it. Treat an
unresolvable citation as a blocking defect rather than a stale link to fix later.

A record of one piece of work, such as a tracker item, an attachment, or a change's
own documents, is not held to this. It describes the system as it stood when it was
written, and is never reworded to follow a later removal. A tool that copies or moves
such a record still keeps its links resolving, as "Relative links work where they sit"
says.

## Relative links work where they sit

A relative link is written for the file that holds it, so whoever follows it — in a
pull request's file view, in an editor, or an agent reading the path — reaches the
target its author meant. Text that will later be copied into another file still links
for the file it sits in now, never for its destination.

A tool that copies a document's text into another file, or moves a document to another
depth, rewrites each relative link the text carries so it names the same target from
its new place, and stops with an error naming any link it cannot keep, rather than
leaving it broken for a reader to find. A record of one piece of work is held to this
as a permanent document is: its exemption from following a later removal does not
exempt the tool that copies or moves it.
