#!/usr/bin/env python3
"""This repository's stand-in for the change workflow's default citation check,
`scripts/check_citations.py [<change>] [--base <branch>] [--json]`.

It is the installed `arkhai-change-workflow`'s `change_workflow/citations.py`, kept
here while `.agents/workflow.toml` turns that default check off, because the
default check's documents cannot be configured. It imports the engine's own
modules, so it parses Markdown, reads the specification indexes and finds changes
exactly as the engine does, and runs under the engine's interpreter (`make
check-citations`). It differs from the engine's in what it reads:

- it leaves out `docs/attachments/`, each attachment a record of the revision it
  names, whose citations are allowed to have moved on (`ATTACHMENTS`);
- a path no tree holds resolves in an unarchived change's documents and in the
  change index when it is, or sits beneath, a path some unarchived change's
  `proposal.md` lists under `## New paths` (`declared_paths`): a change names what
  it will create before it exists, and a permanent document never may;
- a test's node id, `file.py::name[::name…]`, resolves when the file does and each
  name after it is a class or function the file defines, a parametrization's
  `[…]` dropped (`_node_problem`), where the engine reads the whole id as a path;
- a release's bill of materials, which only its release branch holds, resolves on
  every branch (`RELEASE_ONLY`; `AGENTS.md`, "Exceptions to shared guidance");
- a bare path the root does not hold resolves where it exists relative to the
  citing document's directory or to its package's root, the nearest directory
  above it holding a `pyproject.toml`, as a package's documents cite its own
  `scripts/` (`_beside`);
- a word's trailing `}` is unwrapped like a bracket, so a path quoted in JSON reads
  as the path (`_CLOSING`).

What the engine's check is follows, as the engine states it.

The citation check, and what every check scoped to a change shares.

A citation is one of four forms, read in every Markdown document the check reads,
outside code blocks and inside code spans alike (`markdown`):

1. a relative link or image, or a reference definition: its file exists, and an
   anchor names a heading's GitHub anchor in it;
2. a bare repository path: a word whose first segment is a file or directory Git
   tracks at the repository's root, which must exist. A word holding `<`, `*`, or
   `{` is a pattern, not a citation, and a path Git ignores is a checkout's own file
   and resolves;
3. a requirement id whose prefix some capability's `index.md` declares: it is a
   requirement of that capability's `spec.md`, or of the deltas of the change named
   or of the change whose document cites it; a retired id is reported as retired;
4. a citation of the workflow guidance's section by name, which exactly one heading
   of the workflow guidance carries: the tracked files tagged `workflow` where a
   tracked file holds the workflow's tag vocabulary, the installed workflow
   guidance otherwise.

A citation of an engineering guidance's section by name is not checked: that
guidance differs from one machine to the next (CW-7x0z).

Named with a change, the check reads the worktree as it stands and reports each
unresolved citation that was not unresolved at the merge-base of `HEAD` and the
change's landing branch — a citation's identity being its document and its target —
or that sits on a line the change added since that merge-base. A root Git tracked at
the merge-base that the worktree does not hold still names a path then: a word
holding a `/` beneath it, or the root file itself; the directory's bare name alone is
a word of the sentence. A change owes what it wrote and what it broke, never what was
broken before it. A specification the
change's deltas create is accepted, its anchors those of the requirements they add,
as is a citation of an archived change's directory, resolved against its archive.
Named with no change, it checks every tracked Markdown file outside the archive, the
changes' `reviews/`, and the attachments.

What the scoped checks share is here: the tree at a revision or as the worktree
stands (`Tree`), the lines added since the merge-base (`added_lines`), the landing
branch (`landing`), the scoping of problems by identity and added line (`scoped`),
the "not checked" report, and a document's tag vocabulary (`vocabulary`).
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path, PurePosixPath
from typing import Callable, Iterable, Mapping, Sequence

from change_workflow import documents, find, markdown, sections, spec_index
from change_workflow.common import CHANGES, StepError, repository_root
from change_workflow.evidence import worktree_tree

ARCHIVE = f"{CHANGES.as_posix()}/archive/"
REVIEWS = "reviews"
# Paths only a release branch holds, which every branch may cite.
RELEASE_ONLY = frozenset({"manifests/release-bom.cdx.json"})
# The heading of a proposal's list of the paths its change creates or may create.
NEW_PATHS = "## New paths"
_LISTED = re.compile(r"^\s*[-*]\s+`([^`]+)`")
# Each attachment records the revision it names; its citations are not checked.
ATTACHMENTS = "docs/attachments/"
SPECS = spec_index.SPECS.as_posix()
WORKFLOW = "workflow"
TAGS = "Tags"
VOCABULARY_COLUMNS = ["Tag", "Kind", "Description"]
NOT_CHECKED, PASSED, FAILED = "not checked", "passed", "failed"

_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_PATTERN = re.compile(r"[<*{]")
# What may wrap a path written in prose: quotes, brackets, and emphasis before it,
# and those and the punctuation of the sentence after it. A leading dot is the
# path's own, as in `.agents/`.
_OPENING = "\"'`([<*_"
_CLOSING = "\"'`)]}>*_,;:.!?"
# A line reference after a path, `file.py:43` or `file.py:43-50`.
_LINE_REFERENCE = re.compile(r":\d+(?:-\d+)?$")
_POSSESSIVE = re.compile(r"['’]s$")
_ARCHIVED = re.compile(r"^\d{4}-\d{2}-\d{2}-(?P<name>.+)$")
_HELD = re.compile(r"^Requirement:\s*(\S+)")


class CheckError(StepError):
    """A scoped check cannot be run: Git cannot answer what it asks."""


def _git(root: Path, *arguments: str, input_: str | None = None) -> str:
    done = subprocess.run(["git", *arguments], cwd=root, capture_output=True, text=True,
                          input=input_)
    if done.returncode != 0:
        raise CheckError(f"git {' '.join(arguments)} failed: {done.stderr.strip()}")
    return done.stdout


# The tree at a revision.

@dataclass
class Tree:
    """The repository's files at `revision`, or, with none, the worktree as it
    stands — tracked files and untracked ones Git does not ignore, deleted files
    gone — each named by its path from the root."""

    root: Path
    revision: str | None = None
    # The tree at the merge-base a scoped check compares this one with, whose roots
    # still name the paths a change deleted (`_path_problem`).
    before: Tree | None = None
    _texts: dict[str, str | None] = field(default_factory=dict, repr=False)
    _documents: dict[str, markdown.Document | None] = field(default_factory=dict, repr=False)
    _ignored: dict[str, bool] = field(default_factory=dict, repr=False)

    @cached_property
    def files(self) -> list[str]:
        tree = self.revision if self.revision is not None else worktree_tree(self.root)
        listed = _git(self.root, "ls-tree", "-r", "-z", "--name-only", "--full-tree", tree)
        return sorted(name for name in listed.split("\0") if name)

    @cached_property
    def _paths(self) -> set[str]:
        found = set(self.files)
        for name in self.files:
            parts = PurePosixPath(name).parts
            found.update("/".join(parts[:end]) for end in range(1, len(parts)))
        return found

    @cached_property
    def tracked(self) -> list[str]:
        """The files Git tracks: a revision's every file, the worktree's those its
        index holds that are still there."""
        if self.revision is not None:
            return self.files
        listed = set(_git(self.root, "ls-files", "-z").split("\0"))
        return [name for name in self.files if name in listed]

    @cached_property
    def roots(self) -> set[str]:
        """The first segment of every tracked path."""
        return {PurePosixPath(name).parts[0] for name in self.tracked}

    def ignored(self, paths: Sequence[str]) -> set[str]:
        """Which of `paths` Git ignores, each path asked of Git once."""
        known = self._ignored
        if asked := [path for path in paths if path not in known]:
            done = subprocess.run(["git", "check-ignore", "--no-index", "--stdin"],
                                  cwd=self.root, input="\n".join(asked) + "\n",
                                  capture_output=True, text=True)
            # 0: some are ignored, 1: none is; anything else is Git failing.
            if done.returncode not in (0, 1):
                raise CheckError(f"git check-ignore failed: {done.stderr.strip()}")
            found = set(done.stdout.split("\n"))
            known.update((path, path in found) for path in asked)
        return {path for path in paths if known[path]}

    def exists(self, path: str) -> bool:
        """Whether `path`, a file or a directory, is in the tree."""
        return path.strip("/") in self._paths or path in ("", ".")

    def read(self, path: str) -> str | None:
        """The text of the file at `path`, or None where there is none."""
        if path not in self._texts:
            self.read_all([path])
        return self._texts[path]

    def document(self, path: str) -> markdown.Document | None:
        """The Markdown file at `path`, parsed once however often it is asked for."""
        if path not in self._documents:
            text = self.read(path)
            self._documents[path] = markdown.parse(text) if text is not None else None
        return self._documents[path]

    def read_all(self, paths: Iterable[str]) -> None:
        """Read every file of `paths` at once, for `read`."""
        wanted = [path for path in paths if path not in self._texts]
        if not wanted:
            return
        present = set(self.files)
        if self.revision is None:
            for path in wanted:
                file = self.root / path
                self._texts[path] = (file.read_text("utf-8", errors="replace")
                                     if path in present and file.is_file() else None)
            return
        for path in wanted:
            self._texts[path] = None
        asked = [path for path in wanted if path in present]
        if not asked:
            return
        # One `cat-file` for every file: a merge-base's documents are many.
        done = subprocess.run(["git", "cat-file", "--batch"], cwd=self.root,
                              input="".join(f"{self.revision}:{path}\n" for path in asked)
                              .encode("utf-8"), capture_output=True)
        if done.returncode != 0:
            raise CheckError(f"git cat-file failed: {done.stderr.decode().strip()}")
        out, at = done.stdout, 0
        for path in asked:
            header_end = out.index(b"\n", at)
            header = out[at:header_end].split()
            at = header_end + 1
            if len(header) == 2 and header[1] == b"missing":
                continue
            size = int(header[2])
            self._texts[path] = out[at:at + size].decode("utf-8", errors="replace")
            at += size + 1


# The landing branch, the merge-base, and the lines added since.

def landing(root: Path, change: str | None, base: str | None) -> str | None:
    """The branch the change lands on: `base`, else its clone's record; None with
    neither, or with no change."""
    if change is None:
        return None
    return base or find.landing_branch(root, change)


def merge_base(root: Path, branch: str) -> str:
    """The merge-base of `HEAD` and `branch`, found as a local branch or, failing
    that, a remote's."""
    candidates = [branch, *(ref for ref in _git(
        root, "for-each-ref", "--format=%(refname)", f"refs/remotes/*/{branch}").split())]
    for candidate in candidates:
        found = subprocess.run(["git", "merge-base", "HEAD", candidate], cwd=root,
                               capture_output=True, text=True)
        if found.returncode == 0:
            return found.stdout.strip()
    raise CheckError(f"no merge-base of HEAD and the landing branch {branch!r}: it is "
                     "neither a branch here nor a remote's")


_HUNK = re.compile(r"^@@ -\d+(?:,\d+)? \+(?P<start>\d+)(?:,(?P<count>\d+))? @@")


def added_lines(root: Path, base: str) -> dict[str, set[int]]:
    """Each file's lines, numbered from 1, that the worktree added since the commit
    `base`: committed, staged, unstaged, and untracked alike, every line of a file
    `base` lacks."""
    added: dict[str, set[int]] = {}
    current: str | None = None
    # Fixed prefixes and unquoted names, whatever the user's configuration says; Git
    # ends a name holding a space with a tab.
    diff = _git(root, "-c", "core.quotePath=off", "diff", "--no-ext-diff", "--no-color",
                "--no-renames", "--src-prefix=a/", "--dst-prefix=b/", "-U0", base, "--")
    for line in diff.splitlines():
        if line.startswith("+++ "):
            name = line[4:].rstrip("\t")
            current = None if name == "/dev/null" else name.removeprefix("b/")
        elif current is not None and (hunk := _HUNK.match(line)):
            start, count = int(hunk["start"]), int(hunk["count"] or "1")
            added.setdefault(current, set()).update(range(start, start + count))
    for path in _git(root, "-c", "core.quotePath=off", "ls-files", "-z", "--others",
                     "--exclude-standard").split("\0"):
        if path and (file := root / path).is_file():
            text = file.read_text("utf-8", errors="replace")
            lines = text.count("\n") + (0 if text.endswith("\n") or not text else 1)
            added[path] = set(range(1, lines + 1))
    return added


# Problems and their scope.

@dataclass(frozen=True)
class Problem:
    """One problem a check reports: where, why, and its identity, by which a problem
    at the merge-base is the same problem. A problem that is not `failing` is
    reported and fails nothing."""

    path: str
    line: int
    message: str
    identity: tuple[str, ...]
    failing: bool = True

    def shown(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


def scoped(now: Sequence[Problem], before: Iterable[tuple[str, ...]],
           added: Mapping[str, set[int]]) -> list[Problem]:
    """The problems of `now` a change owes: each whose identity is not among those
    `before`, or that sits on a line it added."""
    old = set(before)
    return [problem for problem in now
            if problem.identity not in old or problem.line in added.get(problem.path, ())]


def not_checked(check: str, change: str) -> str:
    return (f"OK: not checked; the {check} check of {change} needs the branch it lands on, "
            f"which no --base names and no clone of the change records: give it with "
            f"--base <branch>")


def report(check: str, change: str | None, found: Sequence[Problem] | None, json_: bool,
           passed: str, failed: str) -> int:
    """Print a check's result as text or JSON, and return its exit status: `found`
    None when it did not check. A problem that fails nothing is printed as a note,
    and the JSON gives it among `notes`, apart from the failing `problems`."""
    failing = [problem for problem in found or [] if problem.failing]
    noted = [problem for problem in found or [] if not problem.failing]
    result = NOT_CHECKED if found is None else FAILED if failing else PASSED
    if json_:
        print(json.dumps({"change": change, "result": result,
                          "problems": [problem.shown() for problem in failing],
                          "notes": [problem.shown() for problem in noted]},
                         ensure_ascii=False))
        return 1 if failing else 0
    if found is None:
        print(not_checked(check, change or ""))
        return 0
    for problem in noted:
        print(f"NOTE: {problem.shown()}")
    for problem in failing:
        print(f"FAIL: {problem.shown()}")
    print(failed if failing else passed)
    return 1 if failing else 0


def parser(check: str, purpose: str) -> argparse.ArgumentParser:
    made = argparse.ArgumentParser(prog="scripts/check_citations.py", description=purpose)
    made.add_argument("change", nargs="?", default=None)
    made.add_argument("--base", default=None)
    made.add_argument("--json", action="store_true")
    return made


def run_scoped(root: Path, change: str | None, base: str | None,
               problems: Callable[[Tree, Sequence[str] | None], list[Problem]]
               ) -> list[Problem] | None:
    """A check's problems: every problem of the worktree with no change, the check
    asked for its whole repository (`paths` None); with one,
    those `scoped` leaves against the merge-base's, the check computing the
    merge-base's problems only for the paths holding a problem now. None when the
    change has no landing branch."""
    if change is None:
        return problems(Tree(root), None)
    branch = landing(root, change, base)
    if branch is None:
        return None
    commit = merge_base(root, branch)
    at_base = Tree(root, commit)
    now = problems(Tree(root, before=at_base), None)
    if not now:
        return []
    before = problems(at_base, sorted({problem.path for problem in now}))
    return scoped(now, (problem.identity for problem in before), added_lines(root, commit))


# Tag vocabularies.

def vocabulary_table(document: markdown.Document) -> markdown.Table | None:
    """The table of the vocabulary a document holds: the first under a heading
    "Tags" whose columns are `Tag | Kind | Description` and which has a row; None
    where the document holds none."""
    for section in document.sections(TAGS):
        for table in document.within(section).tables:
            if table.header == VOCABULARY_COLUMNS and table.rows:
                return table
    return None


def vocabulary(document: markdown.Document) -> tuple[str, list[str]] | None:
    """The layer and tags of the vocabulary a document holds, its first row's tag the
    layer; None where the document holds none."""
    table = vocabulary_table(document)
    if table is None:
        return None
    tags = [row[0].strip("` ") for row in table.rows if row]
    return tags[0], tags


# The citation check.

@dataclass
class _Context:
    """What resolving a citation in one tree reads beyond the document."""

    tree: Tree
    change: str | None
    deltas: dict[str, spec_index.Deltas]
    created: set[str]
    prefixes: dict[str, str]
    held: dict[str, set[str]]
    retired: dict[str, set[str]]
    guidance: dict[str, int]
    archived: dict[str, str]
    change_deltas: Callable[[str], dict[str, spec_index.Deltas]]
    declared: set[str] = field(default_factory=set)


def documents_of(paths: Iterable[str]) -> list[str]:
    """The Markdown files of `paths` a whole-repository check reads: every one but
    the archive's, the changes' records, and the attachments."""
    return [path for path in paths if path.endswith(".md")
            and not path.startswith(ARCHIVE)
            and not path.startswith(ATTACHMENTS)
            and not (path.startswith(f"{CHANGES.as_posix()}/")
                     and PurePosixPath(path).parts[3:4] == (REVIEWS,))]


def _change_of(path: str) -> str | None:
    """The active change whose directory holds `path`."""
    parts = PurePosixPath(path).parts
    prefix = CHANGES.parts
    if parts[:len(prefix)] == prefix and len(parts) > len(prefix) + 1 \
            and parts[len(prefix)] != "archive":
        return parts[len(prefix)]
    return None


def declared_paths(tree: Tree) -> set[str]:
    """Every path an unarchived change's `proposal.md` lists under `## New paths`,
    each a bullet whose first code span is the path, a trailing `/` dropped."""
    declared: set[str] = set()
    proposals = [path for path in tree.files if path.endswith("/proposal.md")
                 and _change_of(path) is not None
                 and len(PurePosixPath(path).parts) == len(CHANGES.parts) + 2]
    tree.read_all(proposals)
    for path in proposals:
        listing = False
        for line in (tree.read(path) or "").splitlines():
            if line.startswith("## "):
                listing = line.strip() == NEW_PATHS
            elif listing and (match := _LISTED.match(line)):
                declared.add(match[1].rstrip("/"))
    return declared


def _declared(context: _Context, document: str, path: str) -> bool:
    """Whether `path` resolves as a declared new path where `document` cites it: in
    an unarchived change's documents or the change index, at or beneath a path some
    unarchived change declares."""
    if not document.startswith(f"{CHANGES.as_posix()}/") or document.startswith(ARCHIVE):
        return False
    path = path.rstrip("/")
    return any(path == new or path.startswith(f"{new}/") for new in context.declared)


def _context(tree: Tree, change: str | None, installed: Path) -> _Context:
    prefixes: dict[str, str] = {}
    held: dict[str, set[str]] = {}
    retired: dict[str, set[str]] = {}
    for path in tree.files:
        parts = PurePosixPath(path).parts
        if not (path.startswith(f"{SPECS}/") and len(parts) == 4 and parts[3] == "index.md"):
            continue
        capability = parts[2]
        index = spec_index.read_index(tree.read(path) or "")
        if index.prefix is None:
            continue
        prefixes[index.prefix] = capability
        retired[capability] = set(index.retired)
        spec = tree.document(f"{SPECS}/{capability}/spec.md")
        held[capability] = {match[1] for heading in (spec.headings if spec else [])
                            if heading.level == 3 and (match := _HELD.match(heading.text))}
    found_deltas: dict[str, dict[str, spec_index.Deltas]] = {}

    def change_deltas(name: str) -> dict[str, spec_index.Deltas]:
        if name not in found_deltas:
            directory = f"{CHANGES.as_posix()}/{name}/specs/"
            found_deltas[name] = {
                PurePosixPath(path).parts[-2]: spec_index.read_deltas(tree.read(path) or "")
                for path in tree.files
                if path.startswith(directory) and path.endswith("/spec.md")
                and len(PurePosixPath(path).parts) == 6}
        return found_deltas[name]

    deltas = change_deltas(change) if change is not None else {}
    created = {f"{SPECS}/{name}/spec.md" for name, delta in deltas.items()
               if delta.added and not tree.exists(f"{SPECS}/{name}/spec.md")}
    archived = {}
    for path in tree.files:
        parts = PurePosixPath(path).parts
        if path.startswith(ARCHIVE) and len(parts) > 4 and (
                match := _ARCHIVED.match(parts[3])):
            archived.setdefault(match["name"], "/".join(parts[:4]))
    return _Context(tree, change, deltas, created, prefixes, held, retired,
                    _workflow_heads(tree, installed), archived, change_deltas,
                    declared_paths(tree))


def _workflow_heads(tree: Tree, installed: Path) -> dict[str, int]:
    """How many sections each heading of the workflow guidance heads: the tracked
    files tagged `workflow` where one holds the workflow's tag vocabulary, the
    guidance installed at `installed` otherwise."""
    tagged = []
    holds = False
    candidates = [path for path in tree.tracked
                  if path.endswith(".md") and not path.startswith(ARCHIVE)]
    tree.read_all(candidates)
    for path in candidates:
        if not (tree.read(path) or "").startswith("---"):
            continue
        document = tree.document(path)
        if document and document.tags and WORKFLOW in document.tags:
            tagged.append(document)
            found = vocabulary(document)
            holds = holds or (found is not None and found[0] == WORKFLOW)
    counts: dict[str, int] = {}
    if holds:
        for document in tagged:
            for heading in document.headings:
                name = " ".join(heading.text.split())
                counts[name] = counts.get(name, 0) + 1
        return counts
    return {name: len(files) for name, files in sections.heads(installed).items()}


def resolved_path(document: str, target: str) -> tuple[str | None, str]:
    """The path, from the root, a relative target names in `document`, and the
    target's fragment; None for a path leaving the repository."""
    path, _, fragment = target.partition("#")
    if not path:
        return document, fragment
    # A path from `/` is from the repository's root, as GitHub reads it.
    joined = (PurePosixPath(path.lstrip("/")) if path.startswith("/")
              else PurePosixPath(document).parent / path)
    parts: list[str] = []
    for part in joined.parts:
        if part == "..":
            if not parts:
                return None, fragment
            parts.pop()
        elif part != ".":
            parts.append(part)
    return "/".join(parts), fragment


def _archived_path(context: _Context, path: str) -> str | None:
    """Where the archive keeps `path`, a path in an archived change's old directory."""
    parts = PurePosixPath(path).parts
    prefix = CHANGES.parts
    if parts[:len(prefix)] == prefix and len(parts) > len(prefix):
        name = parts[len(prefix)]
        if name in context.archived:
            return "/".join([context.archived[name], *parts[len(prefix) + 1:]])
    return None


def _anchors(context: _Context, path: str) -> set[str] | None:
    """The anchors of the Markdown file at `path`, a specification read as the named
    change's deltas leave it; None for a file that is not Markdown."""
    if not path.endswith(".md"):
        return None
    parsed = context.tree.document(path)
    known = parsed.anchors() if parsed is not None else set()
    parts = PurePosixPath(path).parts
    if path.startswith(f"{SPECS}/") and len(parts) == 4 and parts[3] == "spec.md":
        delta = context.deltas.get(parts[2])
        if delta is not None:
            known = (known - {spec_index.requirement_anchor(name) for name in delta.removed}
                     ) | {spec_index.requirement_anchor(name) for name in delta.present}
    return known


def is_url(target: str) -> bool:
    """Whether a link's target is a URL, with a scheme or from `//`, no file of the
    repository."""
    return bool(_SCHEME.match(target)) or target.startswith("//")


def _link_problem(context: _Context, document: str, target: str) -> str | None:
    if not target or is_url(target):
        return None
    path, fragment = resolved_path(document, target)
    if path is None:
        return f"the link {target} leaves the repository"
    if not context.tree.exists(path) and path not in context.created:
        moved = _archived_path(context, path)
        if moved is not None and context.tree.exists(moved):
            path = moved
        elif path in context.tree.ignored([path]):
            return None
        else:
            return f"the link {target} names {path}, which does not exist"
    if not fragment:
        return None
    known = _anchors(context, path)
    if known is None or fragment in known:
        return None
    return f"the link {target}: {PurePosixPath(path).name} has no heading #{fragment}"


def words(text: str) -> list[str]:
    """The words of a line or a code span that may be paths, as a bare repository
    path is read: unwrapped of quotes, brackets, emphasis, a possessive, a line
    reference, and a leading `./`; a pattern or a link's syntax is none."""
    found = []
    # A backtick ends a word: a code span's text is read as a span of its own.
    for word in re.split(r"[\s`]+", text):
        # A link's target is read as a link, from its document.
        if "](" in word or "][" in word or _PATTERN.search(word):
            continue
        word = _POSSESSIVE.sub("", word.lstrip(_OPENING).rstrip(_CLOSING))
        while word.startswith("./"):
            word = word[2:]
        word = _LINE_REFERENCE.sub("", word).rstrip(_CLOSING)
        if word:
            found.append(word)
    return found


def _node_problem(context: _Context, path: str, names: str) -> str | None:
    """Why the node id naming `names` in the file at `path` resolves to nothing, or
    None when the file defines each name as a class or a function."""
    text = context.tree.read(path) or ""
    for name in names.split("::"):
        name = name.split("[", 1)[0]
        if not re.search(rf"^[ \t]*(?:async[ \t]+def|def|class)[ \t]+{re.escape(name)}\b",
                         text, re.MULTILINE):
            return f"the test {names} is not defined in {path}"
    return None


def _beside(context: _Context, document: str, path: str) -> str | None:
    """Where `path` exists relative to the directory of `document`, or else to its
    package's root, the nearest directory above it holding a `pyproject.toml`; None
    where neither holds it."""
    near, _ = resolved_path(document, path)
    if near is not None and context.tree.exists(near):
        return near
    for package in PurePosixPath(document).parents:
        if package == PurePosixPath("."):
            return None
        if context.tree.exists(f"{package}/pyproject.toml"):
            near = f"{package}/{path}"
            return near if context.tree.exists(near) else None
    return None


def _path_problem(context: _Context, document: str, word: str) -> str | None:
    path = word.split("#", 1)[0]
    path, _, names = path.partition("::")
    if names and not context.tree.exists(path) and (near := _beside(context, document, path)):
        path = near
    if names and context.tree.exists(path):
        return _node_problem(context, path, names)
    first = PurePosixPath(path).parts[0] if path and not path.startswith("/") else None
    if first is None or _SCHEME.match(path):
        return None
    if first not in context.tree.roots:
        # A root the change deleted names a path beneath it, or is the root file
        # itself; a directory's bare name alone is a word of the sentence.
        before = context.tree.before
        if before is None or first not in before.roots or (
                "/" not in path and path not in before.files):
            return None
    if context.tree.exists(path) or path in context.created:
        return None
    moved = _archived_path(context, path.rstrip("/"))
    if moved is not None and context.tree.exists(moved):
        return None
    if path.rstrip("/") in context.tree.ignored([path.rstrip("/")]):
        return None
    if _declared(context, document, path) or path.rstrip("/") in RELEASE_ONLY:
        return None
    if _beside(context, document, path) is not None:
        return None
    return f"the path {path} does not exist"


def _id_problems(context: _Context, document: str, text: str) -> list[tuple[str, str]]:
    """Each requirement id `text` cites that resolves nowhere, with why."""
    found = []
    owner = _change_of(document)
    owner_deltas = context.change_deltas(owner) if owner and owner != context.change else {}
    for prefix, capability in context.prefixes.items():
        for cited in re.findall(rf"(?<![\w-]){prefix}-[a-z0-9]{{4}}(?![\w-])", text):
            present = {name.split()[0] for deltas in (context.deltas, owner_deltas)
                       for name in (deltas.get(capability) or spec_index.Deltas()).present
                       if name.strip()}
            if cited in context.held.get(capability, set()) | present:
                continue
            if cited in context.retired.get(capability, set()):
                if document == f"{SPECS}/{capability}/index.md":
                    # The index lists the ids it retired.
                    continue
                found.append((cited, f"{cited} is a retired id of {capability}'s "
                                     "specification"))
            else:
                found.append((cited, f"{cited} is no requirement of {capability}'s "
                                     "specification or the change's deltas"))
    return found


def citation_problems(tree: Tree, change: str | None, paths: Sequence[str] | None = None,
                      installed: Path | None = None) -> list[Problem]:
    """Every unresolved citation of the documents `paths` names, or of every Markdown
    file of `tree` a whole-repository check reads, workflow sections resolving
    against the guidance at `installed`, the running engine's by default, where the
    tree holds none of its own."""
    wanted = documents_of(tree.files) if paths is None else [path for path in paths
                                                             if tree.exists(path)]
    tree.read_all(wanted)
    context = _context(tree, change, installed if installed is not None
                       else documents.path(documents.GUIDANCE))
    found: list[Problem] = []
    for path in wanted:
        document = tree.document(path)
        if document is None:
            continue
        for link in sorted([*document.links, *document.definitions],
                           key=lambda link: link.line):
            if why := _link_problem(context, path, link.target):
                found.append(Problem(path, link.line, why, (path, link.target)))
        # A reference definition's target is read as a link, from its document.
        defining = {link.line for link in document.definitions}
        texts = [(line.number, line.text) for line in document.prose()] + [
            (span.line, span.text) for span in document.spans]
        for number, line in sorted(texts):
            for word in [] if number in defining else words(line):
                if why := _path_problem(context, path, word):
                    found.append(Problem(path, number, why, (path, word)))
            for cited, why in _id_problems(context, path, line):
                found.append(Problem(path, number, why, (path, cited)))
        prose = "\n".join(line.text if line.kind == markdown.PROSE else ""
                          for line in document.lines)
        for number, name in sections.cited_lines(prose, sections.WORKFLOW):
            count = context.guidance.get(name, 0)
            if count != 1:
                why = (f'the workflow guidance\'s section "{name}" heads '
                       + ("no section" if not count else f"{count} sections"))
                found.append(Problem(path, number, why, (path, f"workflow: {name}")))
    return _distinct(found)


def _distinct(found: list[Problem]) -> list[Problem]:
    """Each problem once: a path in a code span is read in its line and in its span,
    and is one problem."""
    seen: set[tuple[str, int, str]] = set()
    kept = []
    for problem in found:
        key = (problem.path, problem.line, problem.message)
        if key not in seen:
            seen.add(key)
            kept.append(problem)
    return kept


def main(argv: Sequence[str] | None = None, root: Path | None = None) -> int:
    """`check citations [<change>] [--base <branch>] [--json]`: 0 when every citation
    it reads resolves, or when it did not check; 1 when one does not, or the change
    is not found; 2 for a usage error."""
    args = parser("citations", "the citations of what a change wrote or broke").parse_args(
        argv)
    change = args.change or None
    try:
        root = repository_root() if root is None else root
        if change is not None:
            find.change_directory(root, change)
        # Named with no change, the check reads the tracked documents; with one, the
        # worktree's, untracked work included.
        found = run_scoped(root, change, args.base, lambda tree, paths: citation_problems(
            tree, change, documents_of(tree.tracked) if change is None else paths))
    except (find.ChangeNotFound, StepError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return report("citations", change, found, args.json,
                  "OK: every citation the check reads resolves.",
                  "\nFAIL: a citation does not resolve; correct its target, or write what it "
                  "cites.")


if __name__ == "__main__":
    sys.exit(main())
