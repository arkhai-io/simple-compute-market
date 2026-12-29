"""A repository with one sample service, `orders`, its client, and a client made for the
repository's own tests, stated in its own `openapi-build.toml`."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from openapi_build.settings import Service, Settings, load

Document = dict[str, Any]
Edit = Callable[[Document], object]

SPECIFICATION = "services/orders/openapi.json"
MAPPING = "services/orders/classes.toml"
CLASSES = "services/orders/src/orders_service/generated"
CLIENT = "clients/orders/src/orders_client/generated"
TEST_CLIENT = "clients/orders/tests/prices_client/generated"
SETTINGS = f"""
[compare]
branch = "main"
release-tags = "orders-v{{version}}"

[[services]]
name = "orders"
specification = "{SPECIFICATION}"

[services.python-classes]
folder = "{CLASSES}"
mapping = "{MAPPING}"

[services.python-client]
folder = "{CLIENT}"

[[test-clients]]
name = "prices"
specification = "clients/orders/tests/prices.json"

[test-clients.python-client]
folder = "{TEST_CLIENT}"
"""
_PRICES = {
    "openapi": "3.1.0",
    "info": {"title": "Prices", "version": "0.1.0"},
    "paths": {"/price": {"get": {"operationId": "read_price", "responses": {"200": {"description": "Answered."}}}}},
}


def orders_document() -> Document:
    document: Document = json.loads(Path(__file__).with_name("openapi.json").read_bytes())
    return document


def edited(edit: Edit, version: str | None = None) -> Document:
    """The orders' specification after `edit`, at `version`."""

    document = orders_document()
    edit(document)
    if version:
        document["info"]["version"] = version
    return document


def operation(document: Document, name: str) -> Document:
    found: Document = next(stated for item in document["paths"].values() for stated in item.values()
                           if isinstance(stated, dict) and stated.get("operationId") == name)
    return found


def orders_repository(root: Path) -> Settings:
    """Write the repository under `root`, one hand-written class standing in for a schema."""

    for file, text in {
        "openapi-build.toml": SETTINGS,
        SPECIFICATION: json.dumps(orders_document(), indent=2),
        MAPPING: '[classes]\nLine = "orders_service.lines.Line"\n',
        "services/orders/src/orders_service/__init__.py": "",
        "services/orders/src/orders_service/lines.py":
            "from pydantic import BaseModel\n\n\nclass Line(BaseModel):\n    item: str\n    quantity: int\n",
        "clients/orders/src/orders_client/__init__.py": "",
        "clients/orders/tests/prices.json": json.dumps(_PRICES),
        "clients/orders/tests/prices_client/__init__.py": "",
        ".gitignore": "generated/\n",
    }.items():
        path = root / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return load(root / "openapi-build.toml")


def edit_specification(root: Path, edit: Edit, version: str | None = None) -> None:
    """Edit the repository's specification as it stands."""

    path = root / SPECIFICATION
    document = json.loads(path.read_bytes())
    edit(document)
    if version:
        document["info"]["version"] = version
    path.write_text(json.dumps(document), encoding="utf-8")


def orders_service(settings: Settings) -> Service:
    return settings.services[0]
