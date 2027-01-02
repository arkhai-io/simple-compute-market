"""A repository's rules module is imported by its name, and refused by it."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from openapi_build import rules
from openapi_build.errors import Refused

PROBLEMS, DIFFERENCES = "def problems(document): return []\n", "def differences(old, new): return []\n"


@pytest.fixture
def installed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A folder of the environment the test runs in."""

    monkeypatch.syspath_prepend(tmp_path)
    return tmp_path


def test_a_module_with_both_functions_is_loaded(installed: Path) -> None:
    (installed / "rules_with_both.py").write_text(PROBLEMS + DIFFERENCES, encoding="utf-8")

    loaded = rules.load("rules_with_both")

    assert loaded is not None
    assert (list(loaded.problems({})), list(loaded.differences({}, {}))) == ([], [])


def test_no_module_named_is_no_rules() -> None:
    assert rules.load(None) is None


@pytest.mark.parametrize(("name", "text", "lacks"), [
    ("rules_without_problems", DIFFERENCES, "problems"), ("rules_without_differences", PROBLEMS, "differences")])
def test_a_module_that_lacks_a_function_is_refused_by_name(installed: Path, name: str, text: str, lacks: str) -> None:
    (installed / f"{name}.py").write_text(text, encoding="utf-8")

    with pytest.raises(Refused, match=f"the rules module {name} has no function {lacks}"):
        rules.load(name)


@pytest.mark.parametrize("text", ["def (\n", "raise RuntimeError('no shop')\n"])
def test_a_module_that_fails_as_it_is_imported_is_refused_by_name(installed: Path, text: str) -> None:
    (installed / "rules_that_fail.py").write_text(text, encoding="utf-8")

    with pytest.raises(Refused, match="the rules module rules_that_fail cannot be imported"):
        rules.load("rules_that_fail")


def test_a_function_that_fails_is_refused_naming_the_module_and_it(installed: Path) -> None:
    (installed / "rules_that_expect_more.py").write_text(
        "def problems(document): yield document['owner']\ndef differences(old, new): return old['owner']\n", encoding="utf-8")
    loaded = rules.load("rules_that_expect_more")
    assert loaded is not None

    with pytest.raises(Refused, match="the rules module rules_that_expect_more failed in problems: KeyError: 'owner'"):
        loaded.problems({})
    with pytest.raises(Refused, match="failed in differences: KeyError: 'owner'"):
        loaded.differences({}, {})


def test_a_relative_name_is_refused_as_the_settings_write_it() -> None:
    with pytest.raises(Refused, match=r"the rules module \.shop cannot be imported"):
        rules.load(".shop")


def test_a_module_that_is_not_installed_is_refused_by_name(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A module in the working directory is not one of the environment.
    (tmp_path / "rules_in_this_folder.py").write_text(PROBLEMS + DIFFERENCES, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(sys, "path", [entry for entry in sys.path if entry])

    with pytest.raises(Refused, match="the rules module rules_in_this_folder cannot be imported"):
        rules.load("rules_in_this_folder")
