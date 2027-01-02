"""The component's boundary, read from a tree of its files: what its modules import, and
the words it uses."""

from __future__ import annotations

import ast
import re
import sys
from collections.abc import Iterable
from pathlib import Path

PACKAGE = "openapi_build"
#: The one module that imports a third-party library, and the command that loads it.
CHECK = "check.py"

MARKET_TERMS = (
    "arkhai", "market", "marketplace", "lease", "leases", "site", "sites", "storefront",
    "provisioning", "buyer", "seller", "escrow", "deal", "deals", "reservation",
    "capacity", "host", "hosts", "listing", "listings", "settlement", "teardown", "reclaim",
    "registry", "bare_metal", "bare-metal", "vm", "vms", "introduction", "custody", "contact",
    "rfq", "scm", "x-scm",
)
"""Words naming the marketplace's concepts, none of which a generic component uses."""

_TERM = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(map(re.escape, MARKET_TERMS)) + r")(?![A-Za-z0-9])",
                   re.IGNORECASE)
#: The distribution's own name, the addresses packages are downloaded from, and the word a
#: lock gives a package index.
_ADMITTED = re.compile(r"arkhai[-_]openapi[-_]build|https://registry\.npmjs\.org|registry = \"https://pypi\.org/simple\"")


def _imported(tree: ast.AST) -> set[str]:
    """The first name of each module imported anywhere in `tree`, one of this package by its
    own second name."""

    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = "." * node.level + (node.module or "")
            names.update(f"{base}.{alias.name}" if base == PACKAGE else base for alias in node.names)
    return names


def third_party_imports(package: Path) -> dict[str, list[str]]:
    """Each module under `package` importing anything but the standard library or the
    component itself, with what it imports."""

    allowed = {*sys.stdlib_module_names, PACKAGE}
    found = {path.relative_to(package).as_posix(): sorted(
        name for name in _imported(ast.parse(path.read_text("utf-8"))) if name.split(".")[0] not in allowed)
        for path in sorted(package.rglob("*.py"))}
    return {path: names for path, names in found.items() if names}


def modules_loading_check(package: Path) -> list[str]:
    """Each module that loads the check as it is imported itself."""

    found = []
    for path in sorted(package.rglob("*.py")):
        tree = ast.parse(path.read_text("utf-8"))
        # What a function imports is loaded when it is called.
        tree.body = [node for node in tree.body if not isinstance(node, ast.FunctionDef)]
        if f"{PACKAGE}.check" in _imported(tree):
            found.append(path.relative_to(package).as_posix())
    return found


def market_terms(root: Path, paths: Iterable[Path]) -> dict[str, list[str]]:
    """Each of `paths` naming a market term, by its path under `root`, with the terms."""

    found = {path.relative_to(root).as_posix(): sorted(
        {term.lower() for term in _TERM.findall(_ADMITTED.sub("", path.read_text("utf-8")))}) for path in paths}
    return {path: terms for path, terms in found.items() if terms}


def files(package: Path) -> list[Path]:
    return sorted(path for path in package.rglob("*") if path.is_file() and "__pycache__" not in path.parts)
