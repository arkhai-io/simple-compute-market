"""The two commands, run in process: what each writes, prints and exits with."""

from __future__ import annotations

from pathlib import Path

import pytest

from drawio_svg import render
from drawio_svg.cli import export_of, main
from tests.fixtures.sources import label, page, rectangle

GOOD = page(rectangle(2, 20, 20, 120, 50), label(3, "A box", 50, 26, 60, 18))
BAD = page(rectangle(2, 20, 20, 120, 50, "rhombus;html=1;"))


def _source(directory: Path, name: str, content: bytes) -> Path:
    path = directory / name
    path.write_bytes(content)
    return path


def test_the_export_sits_beside_its_source_under_its_name() -> None:
    assert export_of(Path("docs/diagrams/overview.drawio")) == Path("docs/diagrams/overview.svg")


def test_render_writes_each_export_beside_its_source(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    first = _source(tmp_path, "first.drawio", GOOD)
    second = _source(tmp_path, "second.drawio", GOOD)

    assert main(["render", str(first), str(second)]) == 0

    assert (tmp_path / "first.svg").read_text(encoding="utf-8") == render(GOOD)
    assert (tmp_path / "second.svg").read_text(encoding="utf-8") == render(GOOD)
    captured = capsys.readouterr()
    assert captured.out == "OK: rendered 2 export(s) beside their sources\n"
    assert captured.err == ""


def test_render_writes_nothing_when_any_source_is_refused(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = _source(tmp_path, "good.drawio", GOOD)
    bad = _source(tmp_path, "bad.drawio", BAD)

    assert main(["render", str(good), str(bad)]) == 1

    assert sorted(path.name for path in tmp_path.iterdir()) == ["bad.drawio", "good.drawio"]
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == f"REFUSED: {bad}: cell 2: kind: `rhombus` is not a shape it draws\n"


def test_check_passes_an_export_that_is_what_its_source_draws(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = _source(tmp_path, "overview.drawio", GOOD)
    main(["render", str(source)])
    capsys.readouterr()

    assert main(["check", str(source)]) == 0

    assert capsys.readouterr().out == "OK: 1 export(s) are what their sources draw\n"


def test_check_names_an_export_that_differs_and_leaves_it(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = _source(tmp_path, "overview.drawio", GOOD)
    export = tmp_path / "overview.svg"
    export.write_text(render(GOOD).replace("A box", "Another box"), encoding="utf-8")
    edited = export.read_bytes()

    assert main(["check", str(source)]) == 1

    assert export.read_bytes() == edited
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (f"REFUSED: {export}: differs: it is not what its source draws; "
                            "render it again\n")


def test_check_names_a_source_with_no_export(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = _source(tmp_path, "overview.drawio", GOOD)

    assert main(["check", str(source)]) == 1

    assert not (tmp_path / "overview.svg").exists()
    assert capsys.readouterr().err == (
        f"REFUSED: {tmp_path / 'overview.svg'}: missing: its source has no export beside it\n")


def test_check_reports_every_source_in_one_run(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    missing = _source(tmp_path, "missing.drawio", GOOD)
    bad = _source(tmp_path, "bad.drawio", BAD)
    absent = tmp_path / "absent.drawio"

    assert main(["check", str(missing), str(bad), str(absent)]) == 1

    lines = capsys.readouterr().err.splitlines()
    assert lines == [
        f"REFUSED: {bad}: cell 2: kind: `rhombus` is not a shape it draws",
        f"REFUSED: {absent}: unreadable: No such file or directory",
        f"REFUSED: {tmp_path / 'missing.svg'}: missing: its source has no export beside it",
    ]


@pytest.mark.parametrize("arguments", [[], ["render"], ["draw", "a.drawio"]])
def test_a_command_given_no_source_or_no_such_command_changes_nothing(
        arguments: list[str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    with pytest.raises(SystemExit) as exited:
        main(arguments)

    assert exited.value.code == 2
    assert list(tmp_path.iterdir()) == []
