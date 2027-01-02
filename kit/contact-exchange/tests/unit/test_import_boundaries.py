"""``market_contact_exchange`` loads none of the storefront's runtime.

The mechanism is two kits: this light one, which buyers install for the
registration, route contract, each party's introductions and the buyer commands, and
``market_contact_exchange_storefront``, the runtime only a storefront composes,
which depends on this one. Both hold the mechanism's scope, so
`make check-architecture` permits an edge between them in either direction and
sees a cycle only once both exist. No module here may therefore reach the
runtime, introduction custody's store, SQLAlchemy or Tink: not by any import
form, and not through a dependency it imports. See
docs/guidance/repository/package-layers.md, "Scope".
"""

from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import market_contact_exchange

FORBIDDEN = {
    "market_contact_exchange_storefront",
    "market_introduction_custody",
    "sqlalchemy",
    "tink",
    "keyset_aead",
}

# Run in a fresh interpreter, so what the probe finds loaded is what importing
# this package loads, not what another test in the session imported.
_PROBE = """
import importlib, json, pkgutil, sys
import market_contact_exchange
for module in pkgutil.walk_packages(
    market_contact_exchange.__path__, "market_contact_exchange."
):
    importlib.import_module(module.name)
print(json.dumps(sorted({name.split(".")[0] for name in sys.modules})))
"""


def test_importing_every_module_loads_none_of_the_runtime() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _PROBE], capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
    assert set(json.loads(result.stdout)) & FORBIDDEN == set()


def _imported_module_names(source_path: Path) -> list[tuple[int, str]]:
    tree = ast.parse(source_path.read_text(), filename=str(source_path))
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                found.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            found.append((node.lineno, node.module or ""))
    return found


def test_no_module_names_the_runtime_in_any_import_form() -> None:
    """Covers imports a module-level load never runs: in a function, under
    ``TYPE_CHECKING``, or behind ``try``."""

    package_root = Path(market_contact_exchange.__file__).parent
    sources = sorted(package_root.rglob("*.py"))
    assert sources
    violations = [
        f"{source_path.relative_to(package_root)}:{line}: imports {module_name!r}"
        for source_path in sources
        for line, module_name in _imported_module_names(source_path)
        if module_name.split(".")[0] in FORBIDDEN
    ]
    assert violations == []
