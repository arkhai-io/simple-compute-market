"""The environment-read check: each use of the environment by each import form, the
resolver variables of each kind of project, the declarations, and the scope."""

from __future__ import annotations

from pathlib import Path

import pytest

import check_environment_reads as checker

STOREFRONT = frozenset({"XDG_CONFIG_HOME"})
PROFILE_LOADED = frozenset({"CONFIG_DIRECTORY", "ACTIVE_PROFILES"})
PROJECT = "services/one"


def _uses(source: str) -> list[tuple[int, str | None, str]]:
    return [(read.line, read.name, read.function) for read in checker.reads(source)]


@pytest.mark.parametrize("source", [
    # import os, and an alias of it
    "import os\nvalue = os.environ['NAME']\n",
    "import os\nvalue = os.environ.get('NAME')\n",
    "import os\nvalue = os.getenv('NAME', 'default')\n",
    "import os as _os\nvalue = _os.environ.get('NAME', '')\n",
    "import os.path\nvalue = os.environ['NAME']\n",
    # from os import ..., and an alias of it
    "from os import environ\nvalue = environ['NAME']\n",
    "from os import environ as env\nvalue = env.get('NAME')\n",
    "from os import getenv\nvalue = getenv('NAME')\n",
    "from os import getenv as read\nvalue = read(key='NAME')\n",
    "from os import *\nvalue = environ['NAME']\n",
    # the other uses of one variable
    "import os\nvalue = 'NAME' in os.environ\n",
    "import os\nvalue = 'NAME' not in os.environ\n",
    "import os\nos.environ['NAME'] = 'value'\n",
    "import os\ndel os.environ['NAME']\n",
    "import os\nos.environ.setdefault('NAME', 'value')\n",
    "import os\nos.environ.pop('NAME', None)\n",
    "import os\nos.putenv('NAME', 'value')\n",
    "import os\nos.unsetenv('NAME')\n",
    # the bytes interface
    "import os\nvalue = os.environb[b'NAME']\n",
    "import os\nvalue = os.getenvb(b'NAME')\n",
])
def test_a_use_naming_a_literal_variable_is_a_read_of_that_variable(source: str) -> None:
    assert _uses(source) == [(2, "NAME", "<module>")]


@pytest.mark.parametrize("use", [
    "call(environ=os.environ)",
    "value = {**os.environ}",
    "value = {**os.environ, 'LC_ALL': 'C'}",
    "value = dict(os.environ)",
    "value = os.environ.copy()",
    "value = list(os.environ)",
    "value = [name for name in os.environ]",
    "value = os.environ",
    "value = os.environ or {}",
    "os.environ.update(values)",
    "value = os.environ[name]",
    "value = os.environ.get(name)",
    "value = os.environ[f'{prefix}_NAME']",
    "value = name in os.environ",
    "value = os.getenv(name)",
    "value = os.getenv",
    "value = dict(os.environb)",
    "os.environ |= values",
])
def test_every_other_use_reads_the_whole_environment(use: str) -> None:
    assert _uses(f"import os\n{use}\n") == [(2, None, "<module>")]


def test_an_in_place_update_through_an_imported_name_is_a_use() -> None:
    source = "from os import environ\nenviron |= values\n"
    assert _uses(source) == [(2, None, "<module>")]


@pytest.mark.parametrize("source", [
    "import os\nvalue = os.path.expandvars('$NAME')\n",
    "import os as _os\nvalue = _os.path.expandvars(path)\n",
    "import os.path\nvalue = os.path.expandvars(path)\n",
    "import os.path as paths\nvalue = paths.expandvars(path)\n",
    "from os import path\nvalue = path.expandvars('$NAME')\n",
    "from os import path as paths\nvalue = paths.expandvars(name)\n",
    "from os import *\nvalue = path.expandvars(name)\n",
    "from os.path import expandvars\nvalue = expandvars(name)\n",
    "from os.path import expandvars as expand\nvalue = map(expand, names)\n",
    "from os.path import *\nvalue = expandvars(name)\n",
    "import posixpath\nvalue = posixpath.expandvars(name)\n",
])
def test_an_expansion_reads_the_whole_environment(source: str) -> None:
    assert _uses(source) == [(2, None, "<module>")]


def test_a_use_belongs_to_the_innermost_function_holding_it() -> None:
    source = (
        "import os\n"
        "def outer():\n"
        "    async def inner():\n"
        "        return dict(os.environ)\n"
        "    return lambda: dict(os.environ)\n"
        "def defaulted(environ=os.environ):\n"
        "    return environ\n"
        "class Loader:\n"
        "    values = dict(os.environ)\n"
        "    def load(self):\n"
        "        return os.environ['NAME']\n"
    )
    assert _uses(source) == [
        (4, None, "inner"), (5, None, "outer"), (6, None, "defaulted"),
        (9, None, "<module>"), (11, "NAME", "load"),
    ]


def test_a_read_nested_in_another_reads_argument_is_its_own_read() -> None:
    source = "import os\nvalue = os.getenv('ONE', os.environ.get('TWO'))\n"
    assert sorted(name for _, name, _ in _uses(source)) == ["ONE", "TWO"]


@pytest.mark.parametrize("source", [
    "import os\nvalue = os.path.join('a', 'b')\n",
    "import os\nvalue = os.getcwd()\n",
    "environ = {}\nvalue = environ['NAME']\n",
    "def read(environ):\n    return environ.get('NAME')\n",
    "from package.os import environ\nvalue = environ['NAME']\n",
    "from .os import environ\nvalue = environ['NAME']\n",
    "import subprocess\nsubprocess.run(['true'])\n",
    # variables the platform fixes, none the caller names
    "import os\nvalue = os.path.expanduser(name)\n",
    "from pathlib import Path\nvalue = Path.home()\n",
    "from fnmatch import path\nvalue = path.expandvars(name)\n",
])
def test_what_does_not_name_the_process_environment_is_not_a_read(source: str) -> None:
    assert _uses(source) == []


def test_a_local_rebinding_is_one_use_of_the_whole_and_is_not_followed() -> None:
    source = "import os\nenvironment = os.environ\nvalue = environment['NAME']\n"
    assert _uses(source) == [(2, None, "<module>")]


def _project(root: Path, source: str, declarations: str = "") -> None:
    module = root / PROJECT / "src" / "package" / "module.py"
    module.parent.mkdir(parents=True)
    module.write_text(source)
    (root / PROJECT / "pyproject.toml").write_text(
        f"[project]\nname = 'one'\n{declarations}")


def _entry(body: str, file: str = "package/module.py") -> str:
    return f'\n[tool.arkhai.environment-reads."{file}"]\n{body}'


def _failures(root: Path, admitted: frozenset[str] = STOREFRONT) -> list[str]:
    return [failure.render()
            for failure in checker.check(root, scope={PROJECT: admitted}, exempt={})[1]]


@pytest.mark.parametrize(("name", "admitted", "refused"), [
    ("XDG_CONFIG_HOME", STOREFRONT, PROFILE_LOADED),
    ("CONFIG_DIRECTORY", PROFILE_LOADED, STOREFRONT),
    ("ACTIVE_PROFILES", PROFILE_LOADED, STOREFRONT),
])
def test_a_resolver_variable_passes_only_in_its_kind_of_project(
        tmp_path: Path, name: str, admitted: frozenset[str], refused: frozenset[str]) -> None:
    _project(tmp_path, f"import os\nvalue = os.environ.get('{name}')\n")
    assert _failures(tmp_path, admitted) == []
    (failure,) = _failures(tmp_path, refused)
    assert failure.startswith(f"{PROJECT}/src/package/module.py:2: reads {name} ")


SOURCE = (
    "import os\n"
    "def launch():\n"
    "    return dict(os.environ), os.environ.get('NAME')\n"
)
DECLARED = "kind = 'subprocess'\nnames = ['NAME']\nwhole = ['launch']\nreason = 'Why.'\n"


def test_declared_reads_pass(tmp_path: Path) -> None:
    _project(tmp_path, SOURCE, _entry(DECLARED))
    assert _failures(tmp_path) == []


def test_a_whole_read_at_module_level_is_declared_by_that_name(tmp_path: Path) -> None:
    _project(tmp_path, "import os\nvalue = dict(os.environ)\n",
             _entry("kind = 'subprocess'\nwhole = ['<module>']\nreason = 'Why.'\n"))
    assert _failures(tmp_path) == []


def test_undeclared_reads_fail_naming_the_file_and_line(tmp_path: Path) -> None:
    _project(tmp_path, SOURCE)
    failures = _failures(tmp_path)
    assert [failure.split(";")[0] for failure in failures] == [
        f"{PROJECT}/src/package/module.py:3: launch uses the whole process environment",
        f"{PROJECT}/src/package/module.py:3: reads NAME from the process environment",
    ]
    assert all(f"declared in {PROJECT}/pyproject.toml" in failure for failure in failures)


def test_an_undeclared_expansion_fails_and_a_declared_one_passes(tmp_path: Path) -> None:
    source = "import os\ndef resolve(entry):\n    return os.path.expandvars(entry)\n"
    _project(tmp_path / "undeclared", source)
    (failure,) = _failures(tmp_path / "undeclared")
    assert failure.startswith(
        f"{PROJECT}/src/package/module.py:3: resolve uses the whole process environment")

    _project(tmp_path / "declared", source,
             _entry("kind = 'subprocess'\nwhole = ['resolve']\nreason = 'Why.'\n"))
    assert _failures(tmp_path / "declared") == []


def test_a_second_whole_read_in_another_function_of_a_declared_file_fails(tmp_path: Path) -> None:
    _project(tmp_path, SOURCE + "def load():\n    return dict(os.environ)\n", _entry(DECLARED))
    (failure,) = _failures(tmp_path)
    assert failure.startswith(
        f"{PROJECT}/src/package/module.py:5: load uses the whole process environment")


@pytest.mark.parametrize(("declarations", "stale"), [
    (_entry(DECLARED) + _entry("kind = 'platform'\nnames = ['GONE']\nreason = 'Why.'\n",
                               file="package/removed.py"),
     "package/removed.py lists GONE in names"),
    (_entry(DECLARED.replace("['NAME']", "['NAME', 'GONE']")),
     "package/module.py lists GONE in names"),
    (_entry(DECLARED.replace("['launch']", "['launch', 'renamed']")),
     "package/module.py lists renamed in whole"),
], ids=["entry", "name", "function"])
def test_a_declaration_matching_no_read_fails(
        tmp_path: Path, declarations: str, stale: str) -> None:
    _project(tmp_path, SOURCE, declarations)
    (failure,) = _failures(tmp_path)
    assert failure.startswith(f"{PROJECT}/pyproject.toml:")
    assert failure.endswith(f"the declaration for {stale}, which matches no read")


def test_a_declared_resolver_variable_matches_no_read(tmp_path: Path) -> None:
    """It needs no declaration, so one would only claim that it does."""
    _project(tmp_path, "import os\nvalue = os.environ.get('XDG_CONFIG_HOME')\n",
             _entry("kind = 'platform'\nnames = ['XDG_CONFIG_HOME']\nreason = 'Why.'\n"))
    (failure,) = _failures(tmp_path)
    assert "lists XDG_CONFIG_HOME in names, which matches no read" in failure


def test_a_stale_declaration_is_named_at_its_own_table(tmp_path: Path) -> None:
    """Two files whose paths end alike each fail at their own line."""
    body = "kind = 'platform'\nnames = ['GONE']\nreason = 'Why.'\n"
    _project(tmp_path, "value = 1\n",
             _entry(body, "other/package/gone.py") + _entry(body, "package/gone.py"))
    assert [failure.split(" lists ")[0] for failure in _failures(tmp_path)] == [
        f"{PROJECT}/pyproject.toml:4: the declaration for other/package/gone.py",
        f"{PROJECT}/pyproject.toml:9: the declaration for package/gone.py",
    ]


@pytest.mark.parametrize(("change", "fault"), [
    (("'subprocess'", "'setting'"), "has kind 'setting', which is none of"),
    (("kind = 'subprocess'\n", ""), "has kind None, which is none of"),
    (("'Why.'", "' '"), "gives no reason"),
    (("reason = 'Why.'\n", ""), "gives no reason"),
    (("reason", "owner = 'x'\nreason"), "has the unknown key 'owner'"),
])
def test_a_misshapen_declaration_fails_at_its_table(
        tmp_path: Path, change: tuple[str, str], fault: str) -> None:
    _project(tmp_path, SOURCE, _entry(DECLARED.replace(*change)))
    (failure,) = _failures(tmp_path)
    assert failure.startswith(f"{PROJECT}/pyproject.toml:4: ")
    assert fault in failure


@pytest.mark.parametrize("body", [
    "kind = 'platform'\nreason = 'Why.'\n",
    "kind = 'platform'\nwhole = true\nreason = 'Why.'\n",
], ids=["nothing", "the whole file"])
def test_a_declaration_of_no_name_or_function_fails(tmp_path: Path, body: str) -> None:
    _project(tmp_path, "value = 1\n", _entry(body))
    assert _failures(tmp_path)


def test_tests_are_not_scanned(tmp_path: Path) -> None:
    _project(tmp_path, "value = 1\n")
    test = tmp_path / PROJECT / "tests" / "test_module.py"
    test.parent.mkdir()
    test.write_text("import os\nvalue = os.environ['NAME']\n")
    assert _failures(tmp_path) == []


def test_a_scoped_or_exempt_project_that_is_gone_fails(tmp_path: Path) -> None:
    scanned, failures = checker.check(
        tmp_path, scope={PROJECT: STOREFRONT}, exempt={"gone": "Why."})
    assert scanned == {}
    assert [failure.render() for failure in failures] == [
        f"{PROJECT}:1: in scope, but no project is there",
        "gone:1: exempt, but no project is there",
    ]


def test_the_registry_alone_is_exempt() -> None:
    assert set(checker.EXEMPT) == {"core/registry"}
    assert not set(checker.EXEMPT) & set(checker.SCOPE)


def test_the_command_names_each_project_it_scanned(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    source = tmp_path / "core/storefront/src"
    source.mkdir(parents=True)
    (source / "module.py").write_text("value = 1\n")
    (tmp_path / "core/storefront/pyproject.toml").write_text("[project]\n")
    checker.main(["--root", str(tmp_path)])
    lines = capsys.readouterr().out.splitlines()
    assert [line for line in lines if line.startswith("scanned")] == [
        "scanned core/storefront: 1 module(s), resolver variables XDG_CONFIG_HOME"]


def test_the_command_prints_each_failure_and_exits_1(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert checker.main(["--root", str(tmp_path)]) == 1
    printed = capsys.readouterr().out
    assert "core/registry:1: exempt, but no project is there" in printed
    assert "FAILED:" in printed
