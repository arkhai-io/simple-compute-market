"""A small service in a tree of its own, for the scripts that read, check and generate
from a specification. Its specification is the admission kit's shelf service's.

A test that runs a pinned generator, the pinned oasdiff, or Node skips where the machine has
not got it, except under `API_GENERATORS_REQUIRED=1`, which CI's packaging job sets: the
generator is then installed from its pins, and a machine without Node, or that cannot
download oasdiff, fails."""

from __future__ import annotations

import http.client
import json
import os
import shutil
from collections.abc import Callable
from importlib import resources
from pathlib import Path
from typing import Any

import pytest

import install_openapi_generator
from api_specifications import Service
from compare_api_specifications import unpack_oasdiff

SHELF = Service("shelf", "shelf/src/shelf_service", "shelf-client/src/shelf_client")
_PROJECT = """[project]
name = "{name}"
version = "0.1.0"
requires-python = ">=3.13"

[build-system]
requires = ["hatchling"]
build-backend = "hatchling.build"

[tool.hatch.build.targets.wheel]
packages = ["src/{package}"]
artifacts = ["src/{package}/generated/"]
"""


def shelf_document() -> dict[str, Any]:
    return json.loads(resources.files("market_authenticated_requests.fixtures").joinpath("openapi.json").read_bytes())


def shelf_tree(root: Path) -> Path:
    """Write the service's project and its client's under `root`, with one class of the
    service's own standing in for a schema."""

    for package in (SHELF.package, SHELF.client):
        directory = root / package
        directory.mkdir(parents=True)
        (directory / "__init__.py").touch()
        (directory.parents[1] / "pyproject.toml").write_text(
            _PROJECT.format(name=directory.name.replace("_", "-"), package=directory.name), encoding="utf-8")
    (root / SHELF.specification).write_text(json.dumps(shelf_document(), indent=2), encoding="utf-8")
    (root / SHELF.class_mapping).write_text('[classes]\nItem = "shelf_service.items.Item"\n', encoding="utf-8")
    (root / SHELF.package / "items.py").write_text(
        "from pydantic import BaseModel\n\n\nclass Item(BaseModel):\n    item: str\n    value: int\n", encoding="utf-8")
    (root / ".gitignore").write_text("generated/\n", encoding="utf-8")
    return root


def edit_document(root: Path, edit: Callable[[dict[str, Any]], object]) -> None:
    path = root / SHELF.specification
    document = json.loads(path.read_bytes())
    edit(document)
    path.write_text(json.dumps(document), encoding="utf-8")


def need_openapi_generator() -> None:
    if os.environ.get("API_GENERATORS_REQUIRED") == "1":
        return
    try:
        install_openapi_generator.installed()
    except install_openapi_generator.InstallError as exc:
        pytest.skip(str(exc))


def need_node() -> None:
    if shutil.which("node") is None:
        if os.environ.get("API_GENERATORS_REQUIRED") == "1":
            pytest.fail("API_GENERATORS_REQUIRED=1, and node is not on PATH")
        pytest.skip("node is not on PATH")


def need_oasdiff(into: Path) -> Path:
    """The pinned oasdiff's program, downloaded where no run has yet."""

    try:
        return unpack_oasdiff(into)
    except (OSError, http.client.HTTPException) as exc:
        if os.environ.get("API_GENERATORS_REQUIRED") == "1":
            raise
        pytest.skip(f"oasdiff could not be downloaded: {exc}")
