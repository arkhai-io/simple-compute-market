---
name: engineering-guidance-intake
description: Review a batch of engineering-guidance candidates (observations or proposed rules another repository's work surfaced against docs/guidance/engineering/) with the owner, one item at a time, then land the agreed amendments. Use when the owner hands over a file of guidance observations or candidates, or asks to assess proposed changes to the engineering guidance.
---

# Engineering guidance intake

This repository owns the engineering guidance, `docs/guidance/engineering/`, and other
repositories read it as their own engineering layer. Their work turns up places where
that guidance was missing, unclear, or not followed, and they hand those over as a
file of candidates. This skill takes such a file through the owner's review to merged
guidance. The skill travels with the engineering guidance: if the guidance moves to a
repository of its own, this skill moves with it.

## Before the first item

1. Read the handoff file whole, and the guidance files it names. Open the evidence it
   points to only where an item's soundness turns on it.
2. Read `docs/guidance/engineering/README.md`: the layer's definition (it holds in a
   repository using neither the change workflow nor OpenSpec), how files are
   organized, and its tag table.
3. Note what the handoff marks as decided by its own owner, as an open question for
   this owner, or as context only. An open question is put to the owner before any
   wording is drafted as settled.

## Assess one item per message

Take the items in order, one per message, and stop after each for the owner's ruling.
Each assessment is short prose under an emoji heading naming the item, and covers:

- **What the guidance says now.** Quote or name the rule that touches it, with its
  file and section. Read the whole relevant file first: a candidate is often already
  answered by a definition elsewhere in it, and then the gap is only that the answer
  is not stated where a reader looks.
- **Whether the rule is sound.** Judge it on its own, not on the authority of the
  repository proposing it. Say why it generalizes beyond the case that surfaced it,
  or why it does not.
- **Which layer owns it.** A rule belongs to the engineering layer only if it can be
  stated without the change workflow, OpenSpec, or one repository's facts. A rule
  about what evidence a change needs, how a check behaves, or when work is re-run is
  the workflow's. A rule naming a sibling repository, a registry, or an organization's
  convention is that repository's own. Decline those here and say where they belong.
- **What you would amend.** The file and section, the exact wording as a quoted
  block, and where it goes. Prefer extending an existing rule to adding one; prefer a
  section in an existing file to a new file, unless the owner expects the topic to
  grow. Say what you would leave out of the handoff's suggestion and why.
- **An outcome line:** `→ **Proposed:** …`, naming each edit or decline.

When the owner pushes back, revise and re-present; an item is settled only by the
owner's explicit word. Ask questions in prose, never through a selector.

## Writing the wording

- Follow `documentation.md`: declarative, present tense, timeless. A reason is stated
  as a fact about the system, never as decision history ("X was rejected").
- Guidance cites no external sources and no reading lists; a rule stands on its own
  correctness. A rule may still require a design to cite something.
- Avoid rules stricter than the case calls for: a rule that adds process belongs to
  the workflow, and one that forbids where it means to discourage will be broken.
- Examples are neutral: no product, repository, or organization names.
- Draw the boundary a rule keeps: say what it does not forbid when a reader could
  over-apply it.

## Landing the agreed edits

Once every item is settled, list the decisions in a table (item, edit or decline), and
ask the owner to approve landing them. Then:

1. Branch from an up-to-date `dev`; name the branch for the batch.
2. Apply the edits. For a new file: frontmatter `tags: [engineering, <tag>]`, an
   opening paragraph stating its scope and its boundary with neighbouring files, and a
   row for its tag in the README's tag table. For a moved section: update the old
   file's opening sentence and tag description, and rewrite every link to the old
   anchor across the repository (`grep -rn '<file>.md#<anchor>'`).
3. Run `make check-guidance` and `make check-doc-citations`; both must pass.
4. Commit, push with `make push-branch` (for a branch with no upstream,
   `change-workflow push --remote origin`), and open a pull request into `dev` that
   lists each amendment.
5. Merge only when the owner has said to: wait for CI, and squash-merge once every
   check passes. Report a failing check rather than merging past it.

## Reporting back

Close with what landed where (pull request, file, section), and what was declined and
to which layer or repository it belongs, so the repository that raised the batch can
be told. Where the handoff names the revision of this repository its source designed
against, list the engineering guidance that has landed since
(`git log <revision>..dev --oneline -- docs/guidance/engineering/`), since a rule the
source never saw is a likely cause of the departures it reports.
