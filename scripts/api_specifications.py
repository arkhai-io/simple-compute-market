#!/usr/bin/env python3
"""The services whose API is a specification, as `openapi-build.toml` states them.

Read through the build tool's own reader. Run as a program, this judges what the tool
cannot, not knowing how this repository's projects are laid out: a specification a package
ships that the file does not name, and a class a mapping names that no project defines.

Usage: `make check-api-specifications`.
"""

from __future__ import annotations

import ast
import sys
from collections.abc import Iterable, Iterator
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools" / "openapi-build" / "src"))

from openapi_build.errors import Refused  # noqa: E402
from openapi_build.settings import SETTINGS_FILE, Settings, load  # noqa: E402
from openapi_build.writers import mapped_classes  # noqa: E402

from uv_project import projects  # noqa: E402

SPECIFICATION_FILE = "openapi.json"


def settings(root: Path = ROOT) -> Settings:
    return load(root / SETTINGS_FILE)


def _settings_of(root: Path) -> Settings | None:
    return settings(root) if (root / SETTINGS_FILE).is_file() else None


def generated_folders(root: Path) -> list[Path]:
    """Every folder of generated code in a tree, there or not; none in a tree that builds
    nothing."""

    stated = _settings_of(root)
    return [root / folder.relative_to(stated.root) for folder in stated.generated_folders()] if stated else []


def class_mappings(root: Path) -> list[Path]:
    """Every file in a tree that names the hand-written classes standing in for schemas."""

    stated = _settings_of(root)
    named = (output.mapping for service in (stated.services if stated else ()) for output in service.outputs)
    return [path for mapping in named if mapping and (path := root / mapping).is_file()]


def without_generated(root: Path, modules: Iterable[Path]) -> list[Path]:
    """`modules` without the generated ones.

    A repository check that walks a project's source answers for what is written by hand,
    and so the same whether or not the folders are there.
    """

    folders = generated_folders(root)
    return [module for module in modules if not any(module.is_relative_to(folder) for folder in folders)]


def unlisted_specifications(root: Path) -> list[str]:
    """The specifications in a project's `src/` that the settings do not name, but a
    generated client's own copy."""

    stated = settings(root)
    listed = {service.specification for service in (*stated.services, *stated.test_clients)}
    found = (path for project in projects(root) for path in sorted((project / "src").rglob(SPECIFICATION_FILE)))
    return [name for path in without_generated(root, found) if (name := path.relative_to(root).as_posix()) not in listed]


def _defines_class(root: Path, import_path: str) -> bool:
    """Whether a module of a project in the tree defines the class at `import_path`."""

    module, _, name = import_path.rpartition(".")
    if not module:
        return False
    where = Path(*module.split("."))
    return any(
        isinstance(node, ast.ClassDef) and node.name == name
        for project in projects(root)
        for source in (project / "src" / where.with_suffix(".py"), project / "src" / where / "__init__.py")
        if source.is_file()
        for node in ast.parse(source.read_text("utf-8")).body
    )


def undefined_classes(root: Path) -> Iterator[str]:
    """Each row of a class mapping whose class no project defines."""

    for service in settings(root).services:
        for output in service.outputs:
            for schema, import_path in mapped_classes(root, output).items():
                if not _defines_class(root, import_path):
                    yield f"{output.mapping}: {schema} is mapped to {import_path}, which no module here defines"


def main(root: Path = ROOT) -> int:
    problems = []
    try:
        problems += [f"{path}: {SETTINGS_FILE} does not name it" for path in unlisted_specifications(root)]
        problems += undefined_classes(root)
    except Refused as exc:
        problems.append(str(exc))
    for problem in problems:
        print(f"ERROR: {problem}", file=sys.stderr)
    if problems:
        return 1
    print(f"OK: {SETTINGS_FILE} names every specification a package ships, and every mapped class exists.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
