"""The component's boundary, which `make check-architecture` does not read.

The architecture check skips `tools/`, so these hold what it would: the component
depends on the standard library and asyncssh alone — no repository package and no other
distribution — and names no concept of the marketplace it serves, so it can be
lifted into its own repository as it stands.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

import pytest

COMPONENT_DIR = Path(__file__).resolve().parents[2]
SOURCE = COMPONENT_DIR / "src" / "ssh_access_probe"
PUBLIC_INDEX = "https://pypi.org/simple"

THIRD_PARTY = {"asyncssh"}
ALLOWED_IMPORTS = set(sys.stdlib_module_names) | {"__future__", "ssh_access_probe"} | THIRD_PARTY

# "host" is absent: SSH names its server keys and its client callback so.
MARKET_TERMS = (
    "arkhai", "market", "marketplace", "lease", "leases", "site", "sites", "storefront",
    "provisioning", "buyer", "seller", "escrow", "deal", "deals", "reservation",
    "capacity", "listing", "settlement", "teardown", "reclaim",
    "bare_metal", "bare-metal", "vm", "vms", "introduction", "introductions", "custody",
    "contact", "contacts", "rfq",
)
"""Words naming the marketplace's concepts, none of which a generic component uses."""

_TERM = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(map(re.escape, MARKET_TERMS)) + r")(?![A-Za-z0-9])",
                   re.IGNORECASE)


def imported_modules(path: Path) -> set[str]:
    """The top-level names a module imports absolutely, wherever the import is."""
    names = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            names.add(node.module.split(".")[0])
    return names


def outside_the_boundary(source: Path) -> dict[str, list[str]]:
    """Each module under `source` importing anything but the standard library, asyncssh,
    or the component itself, with what it imports."""
    found = {
        str(path.relative_to(source)): sorted(imported_modules(path) - ALLOWED_IMPORTS)
        for path in sorted(source.rglob("*.py"))
    }
    return {path: names for path, names in found.items() if names}


def market_terms(source: Path) -> dict[str, list[str]]:
    """Each module under `source` naming a market term, with the terms it names."""
    found = {
        str(path.relative_to(source)): sorted({m.lower() for m in _TERM.findall(path.read_text())})
        for path in sorted(source.rglob("*.py"))
    }
    return {path: terms for path, terms in found.items() if terms}


def test_the_source_imports_only_asyncssh_the_standard_library_and_itself() -> None:
    assert sorted(SOURCE.rglob("*.py"))
    assert outside_the_boundary(SOURCE) == {}


@pytest.mark.parametrize(("planted", "named"), [
    ("from market_config import secret_at_rest\n", "market_config"),
    ("import injected_time\n", "injected_time"),
    ("def later():\n    from market_introduction_custody import store\n", "market_introduction_custody"),
    ("from cryptography import x509\n", "cryptography"),
    ("import paramiko\n", "paramiko"),
], ids=["repository-package", "standalone-sibling", "local-import", "asyncssh-dependency", "distribution"])
def test_a_planted_import_of_a_repository_package_or_another_distribution_is_found_by_name(
        tmp_path: Path, planted: str, named: str) -> None:
    source = tmp_path / "ssh_access_probe"
    source.mkdir()
    (source / "clean.py").write_text("import json\nimport asyncssh\nfrom ssh_access_probe.probe import probe\n")
    (source / "planted.py").write_text(planted)

    assert outside_the_boundary(source) == {"planted.py": [named]}


def test_the_source_names_no_market_concept() -> None:
    assert market_terms(SOURCE) == {}


@pytest.mark.parametrize("planted", [
    "# A lease's secret is read here.\n",
    'PROTOCOL = "introduction-custody.v1"\n',
    "def encrypt_contact(): ...\n",
])
def test_a_planted_market_term_is_found(tmp_path: Path, planted: str) -> None:
    source = tmp_path / "ssh_access_probe"
    source.mkdir()
    (source / "clean.py").write_text("# A value is bound to its associated data; a website is not a term.\n")
    (source / "planted.py").write_text(planted)

    assert list(market_terms(source)) == ["planted.py"]


def test_the_runtime_dependency_is_asyncssh_alone_with_a_floor() -> None:
    project = tomllib.loads((COMPONENT_DIR / "pyproject.toml").read_text(encoding="utf-8"))["project"]

    assert project["dependencies"] == ["asyncssh>=2.21.0"]
    assert "optional-dependencies" not in project


def test_the_lock_resolves_nothing_from_the_wheelhouse() -> None:
    lock = tomllib.loads((COMPONENT_DIR / "uv.lock").read_text(encoding="utf-8"))

    sources = {package["name"]: package["source"] for package in lock["package"]}

    assert sources.pop("arkhai-ssh-access-probe") == {"editable": "."}
    off_index = {name: source for name, source in sources.items()
                 if source != {"registry": PUBLIC_INDEX}}
    assert off_index == {}
