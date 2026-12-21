"""A change's untracked review records are not checked for citations."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

import openspec_stand_in
from workflow_stand_in import change as found_as, put_on_path

ACTIVE = found_as("shape-bounds", "openspec/changes/shape-bounds")
ARCHIVED = found_as("shape-bounds", "openspec/changes/archive/2026-10-14-shape-bounds",
                  archived=True)

_SPEC = importlib.util.spec_from_file_location(
    "check_doc_citations", Path(__file__).resolve().parents[1] / "check_doc_citations.py"
)
assert _SPEC and _SPEC.loader
checker = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(checker)


def _workflow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, found=ACTIVE,
              created: tuple[str, ...] = ()) -> None:
    """The workflow's command, a stand-in outside the test's root, answering that the
    change is `found`, and that its deltas create `created`."""
    put_on_path(monkeypatch, tmp_path.parent / f"{tmp_path.name}-workflow", found, created)


@pytest.fixture(autouse=True)
def _active(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _workflow(tmp_path, monkeypatch)
    _openspec(tmp_path)


def _change(root: Path) -> Path:
    change = root / "openspec/changes/shape-bounds"
    (change / "reviews/transcripts").mkdir(parents=True)
    (change / "specs/kit").mkdir(parents=True)
    for name in ("why", "specs/kit/spec", "reviews/03-review", "reviews/transcripts/03-note"):
        (change / f"{name}.md").write_text("cites openspec/changes/gone.md\n", "utf-8")
    return change


def test_review_records_are_not_documents_of_a_change(tmp_path: Path) -> None:
    change = _change(tmp_path)

    found = checker.documents(tmp_path, "shape-bounds")

    assert [path.relative_to(change).as_posix() for path in found] == [
        "specs/kit/spec.md", "why.md"]


def test_repository_view_also_skips_review_records(tmp_path: Path) -> None:
    _change(tmp_path)

    found = checker.documents(tmp_path)

    assert not any("reviews" in path.parts for path in found)
    assert len(found) == 2


def test_a_change_is_found_by_name_once_archived(tmp_path: Path,
                                                monkeypatch: pytest.MonkeyPatch) -> None:
    _workflow(tmp_path, monkeypatch, ARCHIVED)
    change = _change(tmp_path)
    archived = tmp_path / "openspec/changes/archive/2026-10-14-shape-bounds"
    archived.parent.mkdir()
    change.rename(archived)

    found = checker.documents(tmp_path, "shape-bounds")

    assert [path.relative_to(archived).as_posix() for path in found] == [
        "specs/kit/spec.md", "why.md"]


def test_an_unknown_change_is_refused(tmp_path: Path) -> None:
    _change(tmp_path)

    with pytest.raises(SystemExit, match="no change 'other'"):
        checker.documents(tmp_path, "other")


def test_an_archived_change_citing_its_own_unarchived_path_resolves(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _workflow(tmp_path, monkeypatch, ARCHIVED)
    archived = tmp_path / "openspec/changes/archive/2026-10-14-shape-bounds"
    archived.mkdir(parents=True)
    (archived / "notes.md").write_text("x", "utf-8")
    (archived / "why.md").write_text(
        "see openspec/changes/shape-bounds/notes.md and openspec/changes/shape-bounds/gone.md,"
        " and docs/missing.md\n",
        "utf-8")

    problems = checker.unresolvable(tmp_path, "shape-bounds")

    assert sorted(cited for _, cited, _ in problems) == [
        "docs/missing.md", "openspec/changes/shape-bounds/gone.md"]


def test_a_cited_agents_path_must_resolve(tmp_path: Path) -> None:
    change = tmp_path / "openspec/changes/shape-bounds"
    change.mkdir(parents=True)
    (tmp_path / ".agents/evidence").mkdir(parents=True)
    (tmp_path / ".agents/evidence/local.md").write_text("# Local\n", "utf-8")
    (change / "why.md").write_text(
        "matches `.agents/evidence/local.md`, not `.agents/gone.json`; "
        "a `.claude/skills/x.md` mirror is not checked\n", "utf-8")

    assert [cited for _, cited, _ in checker.unresolvable(tmp_path, "shape-bounds")] == [
        ".agents/gone.json"]


def test_a_checkouts_local_configuration_need_not_exist(tmp_path: Path) -> None:
    # A checkout's local configuration is on no branch, so a citation of it does
    # not resolve to a file, while any other absent path still fails, ignored or not.
    change = tmp_path / "openspec/changes/shape-bounds"
    change.mkdir(parents=True)
    (tmp_path / ".gitignore").write_text("*.local.toml\n", "utf-8")
    (change / "why.md").write_text(
        "`.agents/workflow.local.toml`, written from `.agents/workflow.local.template.toml`, "
        "not `.agents/other.local.toml`\n", "utf-8")

    assert [cited for _, cited, _ in checker.unresolvable(tmp_path, "shape-bounds")] == [
        ".agents/other.local.toml", ".agents/workflow.local.template.toml"]


def test_a_citation_check_meets_a_specification_the_change_creates(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """The workflow's `check spec-index --json` lists the specification the change's
    delta creates, and the citation check, reading it through the command, accepts
    the citation; what a delta creates is the workflow's to compute."""
    _workflow(tmp_path, monkeypatch, created=("openspec/specs/new-flow/spec.md",))
    change = tmp_path / "openspec/changes/shape-bounds"
    change.mkdir(parents=True)
    (change / "why.md").write_text(
        "writes openspec/specs/new-flow/spec.md, not openspec/specs/new-flow/README.md"
        " or openspec/specs/other-flow/spec.md\n",
        "utf-8")

    assert [cited for _, cited, _ in checker.unresolvable(tmp_path, "shape-bounds")] == [
        "openspec/specs/new-flow/README.md", "openspec/specs/other-flow/spec.md"]
    # The repository-wide view holds every document, permanent ones among them, to
    # what exists.
    assert "openspec/specs/new-flow/spec.md" in [
        cited for _, cited, _ in checker.unresolvable(tmp_path)]


def test_an_active_change_citing_its_own_path_must_resolve_as_written(tmp_path: Path) -> None:
    change = tmp_path / "openspec/changes/shape-bounds"
    change.mkdir(parents=True)
    (change / "why.md").write_text("see openspec/changes/shape-bounds/gone.md\n", "utf-8")

    assert [cited for _, cited, _ in checker.unresolvable(tmp_path, "shape-bounds")] == [
        "openspec/changes/shape-bounds/gone.md"]


def _specs(root: Path) -> None:
    (root / "openspec/changes/open-one").mkdir(parents=True)
    (root / "openspec/changes/archive/2026-10-01-old-one").mkdir(parents=True)
    for capability in ("kit", "planning-governance"):
        (root / "openspec/specs" / capability).mkdir(parents=True)


def test_a_specification_naming_a_change_is_reported(tmp_path: Path) -> None:
    _specs(tmp_path)
    spec = tmp_path / "openspec/specs/kit/spec.md"
    spec.write_text("Gap in `open-one`, once `old-one`, see openspec/changes/README.md.\n", "utf-8")

    found = checker.change_references(tmp_path)

    assert sorted(found) == [
        ("a path under openspec/changes/", "openspec/specs/kit/spec.md"),
        ("old-one", "openspec/specs/kit/spec.md"),
        ("open-one", "openspec/specs/kit/spec.md"),
    ]


def test_a_capability_governing_changes_may_name_their_directory(tmp_path: Path) -> None:
    _specs(tmp_path)
    (tmp_path / "openspec/specs/planning-governance/spec.md").write_text(
        "The index is openspec/changes/README.md.\n", "utf-8")
    (tmp_path / "openspec/specs/kit/spec.md").write_text("A `plain-word` and an anchor.\n", "utf-8")

    assert checker.change_references(tmp_path) == []


def test_the_architecture_and_a_handbook_name_no_change_but_may_name_the_directory(tmp_path: Path) -> None:
    _specs(tmp_path)
    docs = tmp_path / "docs"
    (docs / "development").mkdir(parents=True)
    (docs / "development/ARCHITECTURE.md").write_text(
        "Transitions live in [`openspec/changes/`](../../openspec/changes/).\n", "utf-8")
    (docs / "operator-handbook.md").write_text("Once `old-one` did this.\n", "utf-8")
    (docs / "guidance/engineering").mkdir(parents=True)
    (docs / "guidance/engineering/rules.md").write_text("See openspec/changes/README.md.\n", "utf-8")
    (docs / "roadmap-like.md").write_text("`open-one` owns it.\n", "utf-8")

    assert checker.change_references(tmp_path) == [
        ("a path under openspec/changes/", "docs/guidance/engineering/rules.md"),
        ("old-one", "docs/operator-handbook.md"),
    ]


#: The file the stand-in OpenSpec's schema generates for the `proposal` artifact: a
#: name of the test's own, so a check that read any other file would find no
#: declaration.
DECLARING = "intent.md"


def _openspec(root: Path, *, refusing: str | None = None) -> Path:
    return openspec_stand_in.put(root, DECLARING, refusing=refusing)


def _declaring(root: Path, directory: str = "openspec/changes/shape-bounds") -> Path:
    """A change whose proposal, `DECLARING`, declares `tools/new-probe/` and
    `docs/new.md` as paths it creates, neither of which exists yet."""
    change = root / directory
    change.mkdir(parents=True)
    (change / DECLARING).write_text(
        "## Why\n\n- `tools/listed-elsewhere/` is not under the heading\n\n"
        "## New paths\n\n- `tools/new-probe/`\n- `docs/new.md`\n\n## Impact\n\n"
        "- `tools/after-the-list/`\n", "utf-8")
    return change


def test_a_change_may_cite_a_path_its_own_proposal_declares(tmp_path: Path) -> None:
    change = _declaring(tmp_path)
    (change / "plan.md").write_text(
        "writes docs/new.md and tools/new-probe/README.md\n", "utf-8")

    assert checker.unresolvable(tmp_path, "shape-bounds") == []
    # The repository-wide view reads the change's documents the same way.
    assert checker.unresolvable(tmp_path) == []


def test_an_undeclared_missing_path_in_the_change_is_refused(tmp_path: Path) -> None:
    change = _declaring(tmp_path)
    (change / "plan.md").write_text(
        "writes docs/new.md, not docs/other.md, tools/listed-elsewhere/a.md or "
        "tools/after-the-list/a.md\n", "utf-8")

    assert sorted(cited for _, cited, _ in checker.unresolvable(tmp_path, "shape-bounds")) == [
        "docs/other.md", "tools/after-the-list/a.md", "tools/listed-elsewhere/a.md"]


def test_a_permanent_document_citing_a_declared_path_is_refused(tmp_path: Path) -> None:
    _declaring(tmp_path)
    (tmp_path / "openspec/specs/kit").mkdir(parents=True)
    (tmp_path / "openspec/specs/kit/spec.md").write_text("see docs/new.md\n", "utf-8")
    (tmp_path / "openspec/changes/other-change").mkdir(parents=True)
    (tmp_path / "openspec/changes/other-change/plan.md").write_text(
        "see tools/new-probe/README.md\n", "utf-8")

    assert sorted((cited, Path(document).relative_to(tmp_path).as_posix())
                  for _, cited, document in checker.unresolvable(tmp_path)) == [
        ("docs/new.md", "openspec/specs/kit/spec.md"),
        ("tools/new-probe/README.md", "openspec/changes/other-change/plan.md"),
    ]


def test_an_archived_change_citing_a_path_it_declared_is_refused(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _workflow(tmp_path, monkeypatch, ARCHIVED)
    archived = _declaring(tmp_path, "openspec/changes/archive/2026-10-14-shape-bounds")
    (archived / "plan.md").write_text("wrote docs/new.md\n", "utf-8")

    # Its own proposal's declaration, and the plan citing it, are both held to what
    # exists.
    assert sorted((cited, Path(document).name)
                  for _, cited, document in checker.unresolvable(tmp_path, "shape-bounds")) == [
        ("docs/new.md", DECLARING), ("docs/new.md", "plan.md")]


def test_the_proposal_is_the_file_openspec_lists(tmp_path: Path) -> None:
    change = _declaring(tmp_path)
    (change / "notes.md").write_text("## New paths\n\n- `docs/other.md`\n", "utf-8")
    (change / "plan.md").write_text("writes docs/new.md and docs/other.md\n", "utf-8")

    # `docs/new.md` is declared in the file OpenSpec lists for the proposal, and
    # admitted; `docs/other.md` only in a file it does not list, and refused.
    assert sorted((cited, Path(document).name) for _, cited, document
                  in checker.unresolvable(tmp_path, "shape-bounds")) == [
        ("docs/other.md", "notes.md"), ("docs/other.md", "plan.md")]


def test_openspec_refusing_ends_the_check_with_its_reason(tmp_path: Path) -> None:
    change = _declaring(tmp_path)
    _openspec(tmp_path, refusing="Error: change 'shape-bounds' not found")
    (change / "plan.md").write_text("writes docs/new.md\n", "utf-8")

    with pytest.raises(SystemExit, match="change 'shape-bounds' not found"):
        checker.unresolvable(tmp_path, "shape-bounds")


def test_openspec_is_asked_only_for_a_citation_nothing_else_resolves(tmp_path: Path) -> None:
    calls = _openspec(tmp_path)
    change = _declaring(tmp_path)
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/here.md").write_text("x", "utf-8")
    (change / DECLARING).write_text("## New paths\n\n- `docs/here.md`\n", "utf-8")
    # A path that exists, and the checkout's local configuration, resolve without it.
    (change / "plan.md").write_text(
        "cites docs/here.md and `.agents/workflow.local.toml`\n", "utf-8")

    assert checker.unresolvable(tmp_path, "shape-bounds") == []
    assert not calls.exists()

    # Unresolved citations in two of the change's documents: asked once for the change.
    (change / "plan.md").write_text("cites docs/here.md and docs/gone.md\n", "utf-8")
    (change / "notes.md").write_text("cites docs/gone2.md\n", "utf-8")
    checker.unresolvable(tmp_path, "shape-bounds")
    assert calls.read_text("utf-8").splitlines() == ["status --change shape-bounds --json"]
