"""The component's boundary, which `make check-architecture` does not read, as its
source and its project state it.

The architecture check skips `tools/`, so these hold what it would: the component
depends on the standard library alone — no repository package and no third-party
distribution — it starts no process, and its source, its vectors, its README and
its project name no concept of the marketplace it serves, so it can be lifted into
its own repository as it stands and adopted by anyone. The built wheel's side of the
boundary is `tests/integration/test_structure.py`.
"""

from __future__ import annotations

import ast
import re
import sys
from pathlib import Path

import pytest

COMPONENT_DIR = Path(__file__).resolve().parents[2]
SOURCE = COMPONENT_DIR / "src" / "drawio_svg"

MARKET_TERMS = (
    "arkhai", "market", "marketplace", "lease", "leases", "site", "sites", "storefront",
    "provisioning", "buyer", "seller", "escrow", "deal", "deals", "reservation",
    "capacity", "host", "hosts", "listing", "settlement", "teardown", "reclaim",
    "bare_metal", "bare-metal", "vm", "vms", "introduction", "introductions", "custody",
    "contact", "contacts", "rfq",
)
"""Words naming the marketplace's concepts, none of which a generic component uses."""

_TERM = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(map(re.escape, MARKET_TERMS)) + r")(?![A-Za-z0-9])",
                   re.IGNORECASE)
# The one name the component carries that is not the marketplace's concept: the
# distribution's.
_ADMITTED = re.compile(r"arkhai[-_]drawio[-_]svg")


def imported_modules(path: Path, package: str) -> set[str]:
    """The full names of the modules a module imports, wherever the import is,
    a relative import resolved against `package`."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"), filename=str(path))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                base = ".".join([package, *([base] if base else [])])
            names.add(base)
    return names


def outside_the_standard_library(source: Path) -> dict[str, list[str]]:
    """Each module under `source` importing anything but the standard library or
    the component itself, with what it imports."""
    allowed = set(sys.stdlib_module_names) | {"__future__", source.name}
    found = {
        str(path.relative_to(source)): sorted(
            name for name in imported_modules(path, source.name)
            if name.split(".")[0] not in allowed)
        for path in sorted(source.rglob("*.py"))
    }
    return {path: names for path, names in found.items() if names}


def starting_processes(source: Path) -> dict[str, list[str]]:
    """Each module under `source` importing a module that starts a process."""
    found = {
        str(path.relative_to(source)): sorted(
            name for name in imported_modules(path, source.name)
            if name.split(".")[0] in ("subprocess", "multiprocessing"))
        for path in sorted(source.rglob("*.py"))
    }
    return {path: names for path, names in found.items() if names}


def market_terms(root: Path, paths: list[Path]) -> dict[str, list[str]]:
    """Each of `paths` naming a market term, by its path under `root`, with the terms
    it names; the distribution's name is not a term."""
    found = {
        str(path.relative_to(root)): sorted(
            {m.lower() for m in _TERM.findall(_ADMITTED.sub("", path.read_text(encoding="utf-8")))})
        for path in paths
    }
    return {path: terms for path, terms in found.items() if terms}


def shipped_and_documented(component: Path) -> list[Path]:
    """The package's every file, its modules and its vectors, the README and the
    project, whose description a package index shows."""
    package = component / "src" / "drawio_svg"
    return [*sorted(path for path in package.rglob("*")
                    if path.is_file() and "__pycache__" not in path.parts),
            component / "README.md", component / "pyproject.toml"]


def test_the_source_imports_only_the_standard_library_and_itself() -> None:
    assert sorted(SOURCE.rglob("*.py"))
    assert outside_the_standard_library(SOURCE) == {}


@pytest.mark.parametrize("planted", [
    "import lxml\n",
    "from release_bom import parse\n",
    "def later():\n    import cairosvg\n",
])
def test_a_planted_import_of_a_package_or_a_distribution_is_found(
        tmp_path: Path, planted: str) -> None:
    source = tmp_path / "drawio_svg"
    source.mkdir()
    (source / "clean.py").write_text("import html\nfrom drawio_svg.render import render\n")
    (source / "planted.py").write_text(planted)

    assert list(outside_the_standard_library(source)) == ["planted.py"]


def test_the_source_starts_no_process() -> None:
    assert starting_processes(SOURCE) == {}


@pytest.mark.parametrize("planted", [
    "import subprocess\n",
    "from subprocess import run\n",
    "def later():\n    import multiprocessing.pool\n",
])
def test_a_planted_import_that_starts_a_process_is_found(tmp_path: Path, planted: str) -> None:
    source = tmp_path / "drawio_svg"
    source.mkdir()
    (source / "clean.py").write_text("import html\n")
    (source / "planted.py").write_text(planted)

    assert list(starting_processes(source)) == ["planted.py"]


def test_the_source_vectors_and_readme_name_no_market_concept() -> None:
    paths = shipped_and_documented(COMPONENT_DIR)

    assert any(path.suffix == ".drawio" for path in paths)
    assert market_terms(COMPONENT_DIR, paths) == {}


@pytest.mark.parametrize(("planted", "path"), [
    ("# A host's diagram is drawn here.\n", "src/drawio_svg/planted.py"),
    ('<mxCell id="2" value="Storefront"/>\n', "src/drawio_svg/vectors/rendered/planted.drawio"),
    ("The diagram of a marketplace is the example.\n", "README.md"),
    ('[project]\ndescription = "The seller\'s diagrams"\n', "pyproject.toml"),
], ids=["module", "vector", "readme", "project"])
def test_a_planted_market_term_is_found(tmp_path: Path, planted: str, path: str) -> None:
    package = tmp_path / "src" / "drawio_svg"
    (package / "vectors" / "rendered").mkdir(parents=True)
    (package / "clean.py").write_text('# A website is not a term.\nNAME = "arkhai-drawio-svg"\n')
    (tmp_path / "README.md").write_text("Installed as `arkhai_drawio_svg`.\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "arkhai-drawio-svg"\n')
    (tmp_path / path).write_text(planted)

    assert list(market_terms(tmp_path, shipped_and_documented(tmp_path))) == [path]
