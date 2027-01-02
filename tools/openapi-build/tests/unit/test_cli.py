"""Every command reports in one form: one line on standard output where it succeeds, and
every note and refusal on standard error."""

from __future__ import annotations

from pathlib import Path

import pytest

from openapi_build.cli import main
from tests.fixtures.orders import MAPPING, SPECIFICATION, orders_repository

COMMANDS = ("check", "generate", "compare", "compile-typescript", "install")


@pytest.fixture
def repository(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    orders_repository(tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_a_success_is_one_line_on_standard_output(repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["check"]) == 0

    assert capsys.readouterr() == ("OK: a client can be made from 1 specification.\n", "")


def test_each_refused_specification_is_named_on_standard_error(
        repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings = "[compare]\nbranch = 'main'\nrelease-tags = 'v{version}'\n"
    for name in ("one", "two", "three"):
        settings += f"[[services]]\nname = '{name}'\nspecification = '{name}.json'\n"
    (repository / "openapi-build.toml").write_text(settings, encoding="utf-8")
    (repository / "two.json").write_bytes((repository / SPECIFICATION).read_bytes())

    assert main(["check"]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert err.splitlines() == ["ERROR: one (one.json): it does not exist", "ERROR: three (three.json): it does not exist"]


@pytest.mark.parametrize("command", COMMANDS)
def test_every_command_refuses_a_settings_file_it_does_not_understand(
        repository: Path, capsys: pytest.CaptureFixture[str], command: str) -> None:
    file = repository / "openapi-build.toml"
    file.write_text(file.read_text("utf-8").replace("services.python-client", "services.ruby-client"), encoding="utf-8")

    assert main([command]) == 1

    out, err = capsys.readouterr()
    assert out == ""
    assert "services orders states ruby-client" in err


def test_a_settings_file_of_another_name_is_read_where_it_is(
        repository: Path, tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    (repository / "openapi-build.toml").rename(repository / "mine.toml")
    monkeypatch.chdir(tmp_path_factory.mktemp("elsewhere"))

    assert main(["check"]) == 1
    assert "ERROR: openapi-build.toml cannot be read" in capsys.readouterr().err
    assert main(["check", "--settings", str(repository / "mine.toml")]) == 0


def test_a_rules_module_that_is_not_installed_is_refused_by_name(
        repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = repository / "openapi-build.toml"
    file.write_text(file.read_text("utf-8") + '[rules]\nmodule = "rules_nobody_installed"\n', encoding="utf-8")

    for command in ("check", "compare"):
        assert main([command]) == 1
        assert "the rules module rules_nobody_installed cannot be imported" in capsys.readouterr().err


def test_generation_does_not_load_the_rules_module(repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    file = repository / "openapi-build.toml"
    file.write_text(file.read_text("utf-8") + '[rules]\nmodule = "rules_nobody_installed"\n', encoding="utf-8")

    # Beneath a folder that holds no output, so no generator runs.
    assert main(["generate", "--within", "services/orders/src/orders_service/api"]) == 0
    assert capsys.readouterr() == ("OK: 0 generated folders are current.\n", "")


def test_a_mapping_that_is_not_there_is_refused(repository: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (repository / MAPPING).unlink()

    assert main(["check"]) == 1
    assert MAPPING in capsys.readouterr().err
