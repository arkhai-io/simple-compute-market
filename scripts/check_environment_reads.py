#!/usr/bin/env python3
"""Fail on a service's read of its environment that nothing allows.

A service's settings reach it through its configuration system, and its environment
only selects which configuration loads
(`docs/guidance/repository/service-configuration.md`). This check scans the source of
each service's composition root and of the packages holding that service's own
behaviour, the projects in `SCOPE`, and refuses every read of the process environment but two kinds:

- a read of the service's resolver variables, by name: `XDG_CONFIG_HOME` in a
  storefront's project, `CONFIG_DIRECTORY` and `ACTIVE_PROFILES` in a profile-loaded
  service's. A loader therefore names them where it reads them; one handed the whole
  environment as a mapping is refused;
- a read its project declares in its `pyproject.toml`, by the file under `src/`:

      [tool.arkhai.environment-reads."package/module.py"]
      kind = "platform"
      names = ["K_SERVICE"]
      whole = ["function"]
      reason = "Why this read is not a setting."

  `kind` is `platform`, a fact the platform sets about where the process runs;
  `subprocess`, an environment handed to a subprocess, or read inside one from its
  parent; or `migration-diagnostic`, a configuration migration naming legacy variables
  still set. `names` lists the variables the file reads by name, and `whole` the
  functions that use the whole environment, `<module>` for a use at module level.

A read is any use of the process environment: `os.environ` and `os.environb`, however
used, a parameter defaulting to one included; `os.getenv`, `os.getenvb`, `os.putenv`
and `os.unsetenv`; and `os.path.expandvars`, which substitutes whatever variables its
argument names. A use naming a literal variable is a named read; every other use, any
expansion among them, reads the whole environment, and belongs to the innermost `def`
whose statement holds it, a parameter default to the `def` it sits in. Names are
resolved from the module's imports of `os` and `os.path`, by any import form and
wherever they sit; a local rebinding of an imported name is not followed, nor is a name
another module imported from `os` and this one imports from there. A loader's own
override layer is not a read in source, and a subprocess started without `env=` reads
nothing here. Nor are `os.path.expanduser`, `Path.home` and `tempfile.gettempdir`
counted: each consults variables fixed by the platform, such as `HOME` and `TMPDIR`,
so none can read a setting its caller names.

It also refuses a declaration that matches no read, so none outlives the code; an
unknown kind, a missing reason, or an entry of another shape; and a project in `SCOPE`
or `EXEMPT` that does not exist, so neither list outlives its projects. Tests are
outside the scan.

Usage: `check_environment_reads.py [--root <repository>]`. It prints each project it
scanned with its count of modules, then each failure by file and line, and exits 1 when there is any.
"""

from __future__ import annotations

import argparse
import ast
import sys
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from api_specifications import without_generated

ROOT = Path(__file__).resolve().parents[1]

_STOREFRONT = frozenset({"XDG_CONFIG_HOME"})
_PROFILE_LOADED = frozenset({"CONFIG_DIRECTORY", "ACTIVE_PROFILES"})

#: Every project scanned, with the resolver variables it may read by name.
SCOPE: Mapping[str, frozenset[str]] = {
    "domains/vms/storefront": _STOREFRONT,
    "domains/vms/negotiation": _STOREFRONT,
    "domains/bare_metal/storefront": _STOREFRONT,
    "domains/apicredits/storefront": _STOREFRONT,
    "core/storefront": _STOREFRONT,
    "kit/storefront": _STOREFRONT,
    "provisioning/compute/service": _PROFILE_LOADED,
    "provisioning/compute/ansible": _PROFILE_LOADED,
    "domains/vms/provisioning/adapter": _PROFILE_LOADED,
    "domains/bare_metal/provisioning/adapter": _PROFILE_LOADED,
    "domains/apicredits/service": _PROFILE_LOADED,
}

#: Every service the rule binds and this check does not scan, with why.
EXEMPT: Mapping[str, str] = {
    "core/registry": "it reads its settings from profile-shaped env files through a "
                     "loader of its own, and is exempt until it moves onto the shared one",
}

KINDS = ("platform", "subprocess", "migration-diagnostic")
MODULE_LEVEL = "<module>"

_MAPPINGS = {"environ", "environb"}
_FUNCTIONS = {"getenv", "getenvb", "putenv", "unsetenv"}
# The members of `os.path` that read variables their argument names.
_EXPANSIONS = {"expandvars"}
# The modules `os.path` is, by name.
_PATH_MODULES = {"os.path", "posixpath", "ntpath"}
# The mapping's methods whose first argument is the one variable they touch.
_KEYED_METHODS = {"get", "pop", "setdefault"}
_ENTRY_KEYS = {"kind", "names", "whole", "reason"}


@dataclass(frozen=True, order=True)
class Read:
    """One use of the process environment: of `name`, or of the whole of it."""

    line: int
    column: int
    name: str | None
    function: str


@dataclass(frozen=True, order=True)
class Failure:
    path: str
    line: int
    message: str

    def render(self) -> str:
        return f"{self.path}:{self.line}: {self.message}"


def _bindings(tree: ast.AST) -> tuple[set[str], set[str], dict[str, str]]:
    """The names bound to the `os` module, to `os.path`, and to their members."""
    modules: set[str] = set()
    paths: set[str] = set()
    members: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "os":
                    modules.add(alias.asname or "os")
                elif alias.name.startswith("os.") and alias.asname is None:
                    modules.add("os")
                elif alias.name in _PATH_MODULES:
                    paths.add(alias.asname or alias.name)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module == "os":
            for alias in node.names:
                if alias.name == "*":
                    members.update({name: name for name in _MAPPINGS | _FUNCTIONS})
                elif alias.name in _MAPPINGS | _FUNCTIONS:
                    members[alias.asname or alias.name] = alias.name
                if alias.name in {"path", "*"}:
                    paths.add(alias.asname or "path")
        elif (isinstance(node, ast.ImportFrom) and node.level == 0
                and node.module in _PATH_MODULES):
            for alias in node.names:
                if alias.name == "*":
                    members.update({name: name for name in _EXPANSIONS})
                elif alias.name in _EXPANSIONS:
                    members[alias.asname or alias.name] = alias.name
    return modules, paths, members


def _literal(node: ast.expr | None) -> str | None:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, str):
            return node.value
        if isinstance(node.value, bytes):
            return node.value.decode(errors="replace")
    return None


def _first_argument(call: ast.Call) -> ast.expr | None:
    if call.args:
        return call.args[0]
    return next((keyword.value for keyword in call.keywords if keyword.arg == "key"), None)


class _Reads(ast.NodeVisitor):
    def __init__(self, tree: ast.AST) -> None:
        self._modules, self._paths, self._members = _bindings(tree)
        self._functions: list[str] = []
        self.found: list[Read] = []
        self.visit(tree)

    def _member(self, node: ast.expr) -> str | None:
        """The member of `os` that `node` names, when it reads the environment."""
        if isinstance(node, ast.Name):
            return self._members.get(node.id)
        if (isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name)
                and node.value.id in self._modules
                and node.attr in _MAPPINGS | _FUNCTIONS):
            return node.attr
        if (isinstance(node, ast.Attribute) and node.attr in _EXPANSIONS
                and self._is_path_module(node.value)):
            return node.attr
        return None

    def _is_path_module(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Name):
            return node.id in self._paths
        return (isinstance(node, ast.Attribute) and node.attr == "path"
                and isinstance(node.value, ast.Name) and node.value.id in self._modules)

    def _is_mapping(self, node: ast.expr) -> bool:
        return self._member(node) in _MAPPINGS

    def _record(self, node: ast.expr, name: str | None) -> None:
        function = self._functions[-1] if self._functions else MODULE_LEVEL
        self.found.append(Read(node.lineno, node.col_offset, name, function))

    def _visit_function(self, node: ast.FunctionDef | ast.AsyncFunctionDef) -> None:
        self._functions.append(node.name)
        self.generic_visit(node)
        self._functions.pop()

    visit_FunctionDef = _visit_function
    visit_AsyncFunctionDef = _visit_function

    def visit_Call(self, node: ast.Call) -> None:
        keyed_method = (isinstance(node.func, ast.Attribute)
                        and node.func.attr in _KEYED_METHODS
                        and self._is_mapping(node.func.value))
        name = _literal(_first_argument(node))
        if name is not None and (keyed_method or self._member(node.func) in _FUNCTIONS):
            self._record(node, name)
            for argument in [*node.args, *(keyword.value for keyword in node.keywords)]:
                self.visit(argument)
            return
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        name = _literal(node.slice)
        if name is not None and self._is_mapping(node.value):
            self._record(node, name)
            return
        self.generic_visit(node)

    def visit_Compare(self, node: ast.Compare) -> None:
        name = _literal(node.left)
        if (name is not None and len(node.ops) == 1
                and isinstance(node.ops[0], (ast.In, ast.NotIn))
                and self._is_mapping(node.comparators[0])):
            self._record(node, name)
            return
        self.generic_visit(node)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        # `environ |= values` stores to the name, and updates the environment.
        if isinstance(node.target, ast.Name) and self._is_mapping(node.target):
            self._record(node.target, None)
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        if isinstance(node.ctx, ast.Load) and self._member(node):
            self._record(node, None)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if self._member(node):
            self._record(node, None)
            return
        self.generic_visit(node)


def reads(text: str, path: str = "<source>") -> list[Read]:
    """Every use of the process environment in one module's source."""
    return sorted(_Reads(ast.parse(text, filename=path)).found)


def _strings(value: Any) -> bool:
    return isinstance(value, list) and all(isinstance(item, str) for item in value)


def _entry_faults(entry: Any) -> list[str]:
    """What is wrong with one declaration's shape, before it is matched."""
    if not isinstance(entry, dict):
        return ["is not a table"]
    faults = [f"has the unknown key {key!r}" for key in sorted(entry.keys() - _ENTRY_KEYS)]
    if entry.get("kind") not in KINDS:
        faults.append(f"has kind {entry.get('kind')!r}, which is none of {', '.join(KINDS)}")
    reason = entry.get("reason")
    if not isinstance(reason, str) or not reason.strip():
        faults.append("gives no reason")
    faults += [f"has {key}, which is not a list of strings"
               for key in ("names", "whole") if not _strings(entry.get(key, []))]
    if not entry.get("names") and not entry.get("whole"):
        faults.append("declares neither names nor whole")
    return faults


def _declared(entry: Any, key: str) -> list[str]:
    value = entry.get(key, []) if isinstance(entry, dict) else []
    return value if _strings(value) else []


def _header_line(manifest: str, file: str) -> int:
    """The line of `file`'s table in the manifest, or 1 when it is written otherwise."""
    for number, line in enumerate(manifest.splitlines(), start=1):
        if line.lstrip().startswith("[tool.arkhai.environment-reads.") and f'"{file}"' in line:
            return number
    return 1


def _check_project(
        root: Path, project: str, admitted: frozenset[str]) -> tuple[int, list[Failure]]:
    """How many modules the project's source holds, and every failure in it."""
    manifest_path = f"{project}/pyproject.toml"
    manifest = (root / manifest_path).read_text(encoding="utf-8")
    declarations = (tomllib.loads(manifest).get("tool", {}).get("arkhai", {})
                    .get("environment-reads", {}))
    failures: list[Failure] = []
    unmatched = {(file, key, value) for file, entry in declarations.items()
                 for key in ("names", "whole") for value in _declared(entry, key)}
    source = root / project / "src"
    modules = without_generated(source, sorted(source.rglob("*.py")))
    for module in modules:
        file = module.relative_to(source).as_posix()
        path = f"{project}/src/{file}"
        entry = declarations.get(file)
        for read in reads(module.read_text(encoding="utf-8"), path):
            if read.name in admitted:
                continue
            key, value = ("whole", read.function) if read.name is None else ("names", read.name)
            if value in _declared(entry, key):
                unmatched.discard((file, key, value))
                continue
            what = (f"{read.function} uses the whole process environment" if read.name is None
                    else f"reads {read.name} from the process environment")
            failures.append(Failure(path, read.line, (
                f"{what}; a setting comes from the service's configuration, whose resolver "
                f"variables here are {' and '.join(sorted(admitted))}, and a read that is not "
                f"a setting is declared in {manifest_path}")))
    for file, entry in declarations.items():
        line = _header_line(manifest, file)
        failures += [Failure(manifest_path, line, f"the declaration for {file} {fault}")
                     for fault in _entry_faults(entry)]
    failures += [
        Failure(manifest_path, _header_line(manifest, file), (
            f"the declaration for {file} lists {value} in {key}, which matches no read"))
        for file, key, value in sorted(unmatched)]
    return len(modules), failures


def check(root: Path = ROOT, scope: Mapping[str, frozenset[str]] = SCOPE,
          exempt: Mapping[str, str] = EXEMPT) -> tuple[dict[str, int], list[Failure]]:
    """How many modules were scanned in each project found, and every failure."""
    scanned: dict[str, int] = {}
    failures: list[Failure] = []
    for project, admitted in scope.items():
        if not (root / project / "src").is_dir() or not (root / project / "pyproject.toml").is_file():
            failures.append(Failure(project, 1, "in scope, but no project is there"))
            continue
        scanned[project], found = _check_project(root, project, admitted)
        failures += found
    failures += [Failure(project, 1, "exempt, but no project is there")
                 for project in exempt if not (root / project / "pyproject.toml").is_file()]
    return scanned, failures


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    options = parser.parse_args(argv)
    scanned, failures = check(options.root.resolve())
    for project, modules in scanned.items():
        print(f"scanned {project}: {modules} module(s), resolver variables "
              f"{', '.join(sorted(SCOPE[project]))}")
    for project, reason in EXEMPT.items():
        print(f"exempt  {project}: {reason}")
    for failure in failures:
        print(failure.render())
    if failures:
        print(f"FAILED: {len(failures)} failure(s)")
        return 1
    print("OK: every environment read in scope is a resolver variable or declared.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
