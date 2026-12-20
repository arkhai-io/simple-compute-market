"""The component's boundary, which `make check-architecture` does not read, as
its source and its project state it.

The architecture check skips `tools/`, so these hold what it would: the component
depends on the standard library alone — no repository package and no third-party
distribution — and its source, its vectors, its README and its project name no
concept of the marketplace it serves, so it can be lifted into its own repository as
it stands and adopted by anyone; and its
core, every module but the two that start a process, imports neither `subprocess`
nor those modules, so a consumer reading documents needs no Git or Docker. The built wheel's
side of the boundary, and the core run where no process can start, are
`tests/integration/test_structure.py`.
"""

from __future__ import annotations

import ast
import re
import sys
import tomllib
from pathlib import Path

import pytest

from tests.fixtures.vectors import missing_from_wheel

COMPONENT_DIR = Path(__file__).resolve().parents[2]
SOURCE = COMPONENT_DIR / "src" / "build_inventory"
PUBLIC_INDEX = "https://pypi.org/simple"
# The modules that start a process; the core is every other module.
PROCESS_MODULES = ("git", "packing")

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
# The names the component carries that are not the marketplace's concepts: the
# layout's own property names, which every reader reads, and the distribution's name.
_ADMITTED = re.compile(
    r"arkhai(?::(?:bom-layout|source-revision|uncommitted|inventory|platform)(?![a-z-])"
    r"|[-_]build[-_]inventory)")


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
            # `from build_inventory import git` imports the module `git`.
            names.update(f"{base}.{alias.name}" for alias in node.names)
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


def core_starting_processes(source: Path) -> dict[str, list[str]]:
    """Each core module under `source` importing `subprocess` or a module that
    starts a process, with what it imports."""
    forbidden = {"subprocess", *(f"{source.name}.{name}" for name in PROCESS_MODULES)}
    found = {}
    for path in sorted(source.rglob("*.py")):
        if path.parent == source and path.stem in PROCESS_MODULES:
            continue
        names = sorted(name for name in imported_modules(path, source.name)
                       if name in forbidden or name.startswith("subprocess."))
        if names:
            found[str(path.relative_to(source))] = names
    return found


def market_terms(root: Path, paths: list[Path]) -> dict[str, list[str]]:
    """Each of `paths` naming a market term, by its path under `root`, with the terms
    it names; the layout's property names and the distribution's name are not terms."""
    found = {
        str(path.relative_to(root)): sorted(
            {m.lower() for m in _TERM.findall(_ADMITTED.sub("", path.read_text(encoding="utf-8")))})
        for path in paths
    }
    return {path: terms for path, terms in found.items() if terms}


def shipped_and_documented(component: Path) -> list[Path]:
    """The package's every file, its modules and its vectors, the README and the
    project, whose description a package index shows."""
    package = component / "src" / "build_inventory"
    return [*sorted(path for path in package.rglob("*")
                    if path.is_file() and "__pycache__" not in path.parts),
            component / "README.md", component / "pyproject.toml"]


def test_the_source_imports_only_the_standard_library_and_itself() -> None:
    assert sorted(SOURCE.rglob("*.py"))
    assert outside_the_standard_library(SOURCE) == {}


@pytest.mark.parametrize("planted", [
    "import httpx\n",
    "from release_bom import parse\n",
    "def later():\n    import yaml\n",
])
def test_a_planted_import_of_a_package_or_a_distribution_is_found(
        tmp_path: Path, planted: str) -> None:
    source = tmp_path / "build_inventory"
    source.mkdir()
    (source / "clean.py").write_text("import json\nfrom build_inventory.names import Names\n")
    (source / "planted.py").write_text(planted)

    assert list(outside_the_standard_library(source)) == ["planted.py"]


def test_the_core_starts_no_process() -> None:
    assert core_starting_processes(SOURCE) == {}
    # The modules that do are outside the core.
    for name in PROCESS_MODULES:
        assert "subprocess" in imported_modules(SOURCE / f"{name}.py", "build_inventory")


@pytest.mark.parametrize("planted", [
    "import subprocess\n",
    "from subprocess import run\n",
    "def later():\n    import subprocess\n",
    "from build_inventory import git\n",
    "from build_inventory.git import ignored_under\n",
    "import build_inventory.git\n",
    "from . import git\n",
    "from .git import ignored_under\n",
    "from build_inventory import packing\n",
    "from build_inventory.packing import pack\n",
    "import build_inventory.packing\n",
    "from .packing import pack\n",
])
def test_the_core_gains_a_subprocess_call(tmp_path: Path, planted: str) -> None:
    source = tmp_path / "build_inventory"
    source.mkdir()
    (source / "git.py").write_text("import subprocess\n")
    (source / "packing.py").write_text("import subprocess\nfrom build_inventory import git\n")
    (source / "clean.py").write_text("import json\nfrom build_inventory import names\n")
    (source / "reader.py").write_text(planted)

    assert list(core_starting_processes(source)) == ["reader.py"]


def test_the_source_vectors_and_readme_name_no_market_concept() -> None:
    paths = shipped_and_documented(COMPONENT_DIR)

    assert any(path.suffix == ".json" for path in paths)
    assert market_terms(COMPONENT_DIR, paths) == {}


@pytest.mark.parametrize(("planted", "path"), [
    ("# A host's chart is packed here.\n", "src/build_inventory/planted.py"),
    ('{"name": "storefront"}\n', "src/build_inventory/vectors/layout-2/valid/planted.cdx.json"),
    ('{"purl": "pkg:oci/arkhai@sha256%3Aab?tag=server-97f39de5e"}\n',
     "src/build_inventory/vectors/layout-2/refused/planted.cdx.json"),
    ('{"name": "arkhai:lease-id", "value": "1"}\n',
     "src/build_inventory/vectors/layout-2/refused/planted.cdx.json"),
    ('{"name": "arkhai:uncommitted-lease"}\n',
     "src/build_inventory/vectors/layout-2/refused/planted.cdx.json"),
    ("The chart `marketplace-node` is the example.\n", "README.md"),
    ('[project]\ndescription = "The storefront\'s inventory"\n', "pyproject.toml"),
], ids=["module", "vector", "namespace", "another-property", "a-property-extended", "readme",
        "project"])
def test_a_planted_market_term_is_found(tmp_path: Path, planted: str, path: str) -> None:
    package = tmp_path / "src" / "build_inventory"
    (package / "vectors" / "layout-2" / "valid").mkdir(parents=True)
    (package / "vectors" / "layout-2" / "refused").mkdir()
    (package / "clean.py").write_text(
        '# A website is not a term; `arkhai:bom-layout` is the layout\'s.\nNAME = "arkhai-build-inventory"\n')
    (tmp_path / "README.md").write_text("`arkhai:uncommitted`, from `arkhai_build_inventory`.\n")
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "arkhai-build-inventory"\n')
    (tmp_path / path).write_text(planted)

    assert list(market_terms(tmp_path, shipped_and_documented(tmp_path))) == [path]


def test_a_vector_left_out_of_the_built_wheel_is_named() -> None:
    source = ["vectors/layout-2/manifest.json", "vectors/layout-2/valid/inventory.cdx.json"]

    assert missing_from_wheel(source, source[:1]) == ["vectors/layout-2/valid/inventory.cdx.json"]
    assert missing_from_wheel(source, source) == []


def test_the_component_declares_no_runtime_dependency() -> None:
    project = tomllib.loads((COMPONENT_DIR / "pyproject.toml").read_text(encoding="utf-8"))[
        "project"]

    assert project["dependencies"] == []
    assert "optional-dependencies" not in project


def test_the_lock_resolves_nothing_from_the_wheelhouse() -> None:
    lock = tomllib.loads((COMPONENT_DIR / "uv.lock").read_text(encoding="utf-8"))

    sources = {package["name"]: package["source"] for package in lock["package"]}

    assert sources.pop("arkhai-build-inventory") == {"editable": "."}
    off_index = {name: source for name, source in sources.items()
                 if source != {"registry": PUBLIC_INDEX}}
    assert off_index == {}
