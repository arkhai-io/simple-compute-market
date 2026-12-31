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

A repository's permanent documents hold three kinds of material. Each document
holds one. To place a statement, ask what would make it wrong.

- **A description of the system** is wrong if the system is otherwise. Write
  its two forms in separate documents.
  - **The contract** states what callers, operators, and consuming components
    can rely on, including operations, states, identifiers, errors, defaults,
    and refusals. Give each guarantee a case that shows it holds. The system
    must satisfy the contract.
  - **The explanation** describes the system's shape, state ownership,
    vocabulary, flows, topology, and reasons for its boundaries. Write it
    once, as narrative, and link to the relevant contract.
- **A rule for work** is wrong if a change's code, tests, or documents fail to
  satisfy it. State the rule once in guidance and link the description it
  relies on.
- **A procedure** tells a reader how to achieve a result such as deploying,
  releasing, or recovering. Keep the whole procedure together in the handbook.

A billing service's contract says it refuses ledger writes from another
service. The architecture explains how keeping the ledger in one service lets
that service order every write. Engineering guidance tells contributors that a new
service reads the ledger only through the billing service's API. The operator handbook gives
the steps to rebuild the ledger after a restore.

A guide or handbook gives readers the configuration context they need for the
procedure. Name the fields it uses, explain what each field does in the task,
and give examples in the form readers write, including any values a step uses.

Link the configuration reference for setting types, defaults, precedence, and
refusals. The reference cites the specification for the system's guarantees
and links the handbook for the full procedure. The system description explains
the design behind those settings.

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

## Permanent documents cite no record of work

A permanent document does not cite a record of one piece of work — a change's documents,
a tracker item, an evidence packet, a run's output — as its source, as proof of what it
says, or as further reading. What a record shows that is true of the system is stated in
the document, as a fact about the system; what was true only of the run stays in the
record. A record describes the system as it stood when it was written, so a citation to
one goes stale without failing: the link still resolves, and the reader is sent to a
description of a system that has since changed.

The citation runs the other way. A record of work — a change in progress, an archived
change, a tracker item — cites the permanent documents its decisions landed in, and
carries its own evidence.

This holds for every permanent document: those "Specifications, guidance, the
architecture description and handbooks name no change" lists, and a repository's other
descriptions, references, guides and stories alike. The place a repository keeps its
records may be named as a whole, as where such records sit.

A permanent document names another repository only to state what its own repository
requires of an artifact it takes from there — a package, an image, a published contract
— identified by name and version; it does not link that repository's documents, changes
or revisions.

## Citations resolve

Every path a permanent document cites exists on the branch that cites it. A
permanent document describing behaviour its branch does not implement is not a
harmless forward reference: it is how work from another branch, or from an earlier
plan, gets treated as inherited without anyone deciding to inherit it. Treat an
unresolvable citation as a blocking defect rather than a stale link to fix later.

While a piece of work is open, the citations of its own documents, such as a change's
design and task list, resolve too, since whoever carries on the work reads what they
cite. A file the work is yet to create is cited as one that does not exist yet. When the work moves a file they name, the path is updated, and nothing the
documents say was done is reworded.

A record of finished work, such as a closed tracker item, an attachment, or an archived
change's documents, is not held to this. It describes the system as it stood when the
work ended, and is never reworded to follow a later removal. A tool that copies or moves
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
as a permanent document is: a finished record's exemption from following a later removal
does not exempt the tool that copies or moves it.
