"""Reject a documentation citation whose target is absent or tombstoned.

A document's citations resolve (docs/guidance/engineering/documentation.md,
"Citations resolve"). Here that holds for every `openspec/`, `docs/`, `tools/`,
`scripts/`, `e2e-tests/` and `.agents/` path a document cites, on the branch
(openspec/specs/market-change-workflow/README.md, "The closing checks"), and an
unresolvable citation is a blocking defect rather than a stale link.
`.agents/` holds the skills this repository keeps, its workflow configuration, and
the evidence kinds' guides; the harness skill directories mirror its skills through
links, so it alone is checked.

The existence test this replaces could not fail on a rename-to-tombstone,
which is the most likely broken citation in a renaming change: a tombstoned
file still exists on disk, so `Path.exists()` is true of a file that is
pending deletion and whose content is gone. The predicate for that lives in
`scripts/tombstones.py` and is imported rather than reimplemented, because a
check that disagreed with the prune utility about what a tombstone is would
pass on files the prune then deletes.

A specification, the guidance, the architecture description and a handbook also name
no change (docs/guidance/engineering/documentation.md, "Specifications, guidance,
the architecture description and handbooks name no change"): a path into a change or the change index
under `openspec/changes/`, or the name of an open or archived change in backticks, is
refused in any file under `openspec/specs/` but the capabilities that govern the change
process itself and the specifications' own README (`CHANGE_SUBJECT`), and in
`docs/guidance/`, `docs/development/ARCHITECTURE.md` and each handbook (`docs/*-handbook.md`). The
changes' directory as a whole may still be named.

Run over permanent documentation and over every unarchived change. Archived
changes are excluded: they are a record of what was true when they were
archived, and their citations are allowed to have moved on. Scoped to one
change by name, the check finds it active or archived, since closeout archives
a change before its review; once it is archived, a citation of the change's own
unarchived path resolves against its archive directory, so the archive move
itself is never reported. Before it is archived, a citation of a capability's
`spec.md` that the change's own delta creates resolves, since closeout checks
citations before the archive writes that file from the delta: the paths it creates
are the ones the workflow's specification index check reports (`check spec-index
<change> --json`), so the two checks agree on what a delta creates. A change's
`reviews/` are excluded too: review records are untracked working notes, never
part of the branch, so a citation in one is not a citation the branch makes. A
checkout's local workflow configuration (`LOCAL_ONLY`) is never on any branch, Git
ignoring it, so a citation of it names a file each checkout holds for itself, and
its absence is no unresolved citation.

An unarchived change names what it will create before it exists: in that change's
own documents only, a path at or beneath one its own proposal lists under
`## New paths` resolves (`declared_paths`), the list read by `scripts/new_paths.py`
as `scripts/check_citations.py` reads it. The proposal is what the pinned OpenSpec
command lists as the change's `proposal` artifact (`scripts/openspec_command.py`),
asked only for a citation in the change's documents that resolves no other way. A
permanent document, another change's documents and an archived change never admit a
declared path: what a change declared either exists once it is archived, or the
citation is stale.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from new_paths import listed_paths  # noqa: E402
from openspec_command import OpenSpecRefused, artifact_files  # noqa: E402
from tombstones import is_tombstone  # noqa: E402
from workflow_command import WorkflowRefused, created_specifications, found_change  # noqa: E402

#: Directories whose paths must resolve when cited.
CITED_ROOTS = ("openspec", "docs", "tools", "scripts", "e2e-tests", ".agents")

#: Suffixes worth checking. A citation without one is usually a directory or
#: prose, and directories are checked separately below.
CITED_SUFFIXES = ("py", "md", "toml", "yml", "yaml", "json", "sh", "mk")

#: The files each checkout keeps for itself, which Git ignores and no branch holds.
LOCAL_ONLY = frozenset({".agents/workflow.local.toml"})

#: The OpenSpec artifact under whose `## New paths` a change declares the paths it
#: creates; its files are the ones `openspec status` lists for it.
PROPOSAL_ARTIFACT = "proposal"

#: A path-looking run inside a document. The lookarounds keep it from biting
#: off the tail of a longer identifier, and the non-greedy body stops at the
#: first suffix match so `a/b.py` is not swallowed into `a/b.py.bak`.
CITATION = re.compile(
    r"(?<![\w./-])((?:%s)/[\w./-]+?\.(?:%s))(?![\w/-])"
    % ("|".join(map(re.escape, CITED_ROOTS)), "|".join(CITED_SUFFIXES))
)


#: Capabilities whose subject is the change process, which cite the change index and
#: the changes' directory as the things they govern; the specifications' own README
#: describes where changes sit beside them.
CHANGE_SUBJECT = frozenset({"market-change-workflow", "planning-governance"})

#: A path under the changes' directory.
CHANGE_PATH = re.compile(r"(?<![\w./-])openspec/changes/[\w.-]")

#: A backticked run that may name a change.
BACKTICKED = re.compile(r"`([a-z0-9][a-z0-9-]*)`")


def _change_names(root: Path) -> frozenset[str]:
    """The name of every open and archived change."""
    changes = root / "openspec" / "changes"
    names = {p.name for p in changes.iterdir() if p.is_dir() and p.name != "archive"}
    archive = changes / "archive"
    if archive.is_dir():
        names.update(re.sub(r"^\d{4}-\d{2}-\d{2}-", "", p.name) for p in archive.iterdir() if p.is_dir())
    return frozenset(names)


def _change_free_documents(root: Path) -> list[Path]:
    """The documents that name no change: the specifications but those of the change
    process, the engineering and repository guidance, the architecture description,
    and the handbooks."""
    specs = root / "openspec" / "specs"
    found = []
    for document in sorted(specs.glob("**/*.md")):
        relative = document.relative_to(specs)
        if relative.parts[0] not in CHANGE_SUBJECT and relative.as_posix() != "README.md":
            found.append(document)
    found.extend(sorted((root / "docs" / "guidance").glob("**/*.md")))
    found.extend(path for path in (root / "docs" / "development" / "ARCHITECTURE.md",) if path.is_file())
    found.extend(sorted((root / "docs").glob("*-handbook.md")))
    return found


def change_references(root: Path) -> list[tuple[str, str]]:
    """Every reference to a change from a document that names none, as (reference,
    document)."""
    names = _change_names(root)
    found: list[tuple[str, str]] = []
    for document in _change_free_documents(root):
        text = document.read_text(encoding="utf-8", errors="ignore")
        cited = {"a path under openspec/changes/" for _ in CHANGE_PATH.finditer(text)}
        cited |= {name for name in BACKTICKED.findall(text) if name in names}
        found.extend((reference, document.relative_to(root).as_posix()) for reference in sorted(cited))
    return found


def _found(root: Path, change: str) -> dict:
    """The change as the workflow's command finds it, active or archived; a change it
    does not find ends the check with its reason."""
    try:
        return found_change(root, change)
    except WorkflowRefused as exc:
        raise SystemExit(str(exc)) from exc


def _change_documents(directory: Path) -> list[Path]:
    return sorted(
        path for path in directory.glob("**/*.md")
        if "reviews" not in path.relative_to(directory).parts
    )


def documents(root: Path, change: str | None = None) -> list[Path]:
    """Documents to check.

    With ``change``, only that change's own documents, active or archived. A
    change's closeout owes the citations it wrote, and gating it on the whole
    repository's documentation debt would make one team's stale runbook block
    everyone else's archival -- which turns a useful check into one people
    route around.

    Without ``change``, every permanent document plus every unarchived
    change, which is the repository-wide view.
    """

    changes = root / "openspec" / "changes"
    if change is not None:
        return _change_documents(root / _found(root, change)["directory"])

    found: list[Path] = []
    for pattern in ("openspec/specs/**/*.md", "docs/**/*.md"):
        found.extend(sorted(root.glob(pattern)))
    found.extend(sorted(changes.glob("*.md")))
    for change in sorted(p for p in changes.iterdir() if p.is_dir()):
        if change.name == "archive":
            continue
        found.extend(_change_documents(change))
    return found


def _created_specs(root: Path, change: str) -> frozenset[str]:
    """Each capability's `spec.md`, as cited, that an active change's deltas write
    when the change is archived, as the workflow's specification index check reports
    them; a refusal ends the check with its reason."""
    try:
        return created_specifications(root, change)
    except WorkflowRefused as exc:
        raise SystemExit(str(exc)) from exc


def declared_paths(root: Path, change_directory: Path) -> frozenset[str]:
    """Every path the change's own proposal lists under `## New paths`, the proposal
    being the files OpenSpec lists for the change's `proposal` artifact; a refusal
    ends the check with its reason."""
    try:
        proposals = artifact_files(root, change_directory.name, PROPOSAL_ARTIFACT)
    except OpenSpecRefused as exc:
        raise SystemExit(str(exc)) from exc
    declared: set[str] = set()
    for proposal in proposals:
        declared |= listed_paths(proposal.read_text(encoding="utf-8", errors="ignore"))
    return frozenset(declared)


def _unarchived_change(root: Path, document: Path) -> Path | None:
    """The directory of the unarchived change holding `document`, if one does."""
    try:
        parts = document.resolve().relative_to(root.resolve()).parts
    except ValueError:
        return None
    if parts[:2] == ("openspec", "changes") and len(parts) > 3 and parts[2] != "archive":
        return root.joinpath(*parts[:3])
    return None


def _is_declared(cited: str, declared: frozenset[str]) -> bool:
    cited = cited.rstrip("/")
    return any(cited == new or cited.startswith(f"{new}/") for new in declared)


def unresolvable(
    root: Path, change: str | None = None
) -> list[tuple[str, str, str]]:
    """Every citation that is absent or points at a tombstone."""

    own: tuple[str, Path] | None = None
    created: frozenset[str] = frozenset()
    if change is not None:
        found = _found(root, change)
        if found["archived"]:
            own = (f"openspec/changes/{change}/", root / found["directory"])
        else:
            created = _created_specs(root, change)
    problems: list[tuple[str, str, str]] = []
    # Read once per change, and only for a citation nothing else resolves, so a
    # run whose citations all resolve never runs OpenSpec.
    declared_by: dict[Path, frozenset[str]] = {}

    def declared_in(holder: Path | None, cited: str) -> bool:
        if holder is None:
            return False
        if holder not in declared_by:
            declared_by[holder] = declared_paths(root, holder)
        return _is_declared(cited, declared_by[holder])

    for document in documents(root, change):
        text = document.read_text(encoding="utf-8", errors="ignore")
        holder = _unarchived_change(root, document)
        for cited in sorted(set(CITATION.findall(text))):
            target = root / cited
            if own and cited.startswith(own[0]):
                target = own[1] / cited[len(own[0]):]
            if not target.exists():
                if (cited not in created and cited not in LOCAL_ONLY
                        and not declared_in(holder, cited)):
                    problems.append(("absent", cited, document.as_posix()))
            elif target.is_file() and is_tombstone(target):
                problems.append(("tombstone", cited, document.as_posix()))
    return problems


def main() -> int:
    root = Path(__file__).resolve().parents[1]
    change = sys.argv[1] if len(sys.argv) > 1 and sys.argv[1] else None
    scanned = documents(root, change)
    problems = unresolvable(root, change)
    references = [] if change else change_references(root)
    scope = (
        "change %s" % change
        if change
        else "permanent documentation + unarchived changes"
    )
    print(
        "Checking documentation citations in %d documents (%s)..."
        % (len(scanned), scope)
    )
    for reference, document in references:
        print(
            "CHANGE:    %s\n  named by %s\n"
            "  specifications, guidance, the architecture and handbooks name no change; state the fact without the pointer"
            % (reference, document)
        )
    if not problems:
        if references:
            print("\n%d reference(s) to a change." % len(references))
            return 1
        print("OK: every cited path resolves and none is a tombstone, and no specification, guidance, architecture or handbook names a change.")
        return 0
    for kind, cited, document in problems:
        if kind == "absent":
            print("MISSING:   %s\n  cited by %s" % (cited, document))
        else:
            print(
                "TOMBSTONE: %s\n  cited by %s\n"
                "  the target is pending deletion; cite its replacement"
                % (cited, document)
            )
    print(
        "\n%d unresolvable citation(s): each is a blocking defect, not a stale "
        "link." % len(problems)
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
