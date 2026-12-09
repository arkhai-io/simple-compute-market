"""The inference service composed with signed authentication, in process; its modules resolve configuration at import."""

from __future__ import annotations

import importlib
import json
import sys
from base64 import urlsafe_b64encode
from pathlib import Path
from typing import Any

from arkhai_api_authority import create_db_engine, migrate_database
from market_identity import Ed25519Signer

# Deterministic development seeds for these tests only; never used on any network.
AUTHORITY_SEED = b"inference-authority-seed-32byte!"
AUTHORITY = Ed25519Signer(AUTHORITY_SEED)
STOREFRONT_SIGNER = Ed25519Signer(b"inference-storefront-seed-32-by!")
GATEWAY_SIGNER = Ed25519Signer(b"inference-gateway-seed-32-bytes!")
OPERATOR_SIGNER = Ed25519Signer(b"inference-operator-seed-32-byte!")

_MODULES = (
    "inference_service.main",
    "inference_service.identity",
    "inference_service.config",
    "inference_service.container",
    "inference_service.migrate",
)


def load_authority(directory: Path, monkeypatch) -> Any:
    """The service trusting the storefront as ``seller``, the gateway as
    ``service`` and the operator, who declares its quota, as ``admin``."""
    seed_file = directory / "site.ed25519"
    seed_file.write_bytes(urlsafe_b64encode(AUTHORITY_SEED).rstrip(b"=") + b"\n")
    (directory / "config.yml").write_text("")
    monkeypatch.setenv("CONFIG_DIRECTORY", str(directory))
    monkeypatch.setenv("INFERENCE_DATABASE_URL", f"sqlite:///{directory / 'inference.db'}")
    monkeypatch.setenv("INFERENCE_SITE_SIGNING_KEY_FILE", str(seed_file))
    monkeypatch.setenv(
        "INFERENCE_TRUSTED_PRINCIPALS",
        "@json "
        + json.dumps(
            {
                "seller": [STOREFRONT_SIGNER.identity.model_dump(mode="json")],
                "service": [GATEWAY_SIGNER.identity.model_dump(mode="json")],
                "admin": [OPERATOR_SIGNER.identity.model_dump(mode="json")],
            }
        ),
    )
    unload_authority()
    main = importlib.import_module("inference_service.main")
    _migrate(directory / "inference.db")
    importlib.import_module("inference_service.container").init()
    return main.app


def _migrate(path: Path) -> None:
    """Build the database as the service's migration command does; startup refuses any other."""
    chain = importlib.import_module("inference_service.migrate").CHAIN
    engine = create_db_engine(f"sqlite:///{path}", is_sqlite=True)
    try:
        migrate_database(engine, chain)
    finally:
        engine.dispose()


def unload_authority() -> None:
    for name in _MODULES:
        sys.modules.pop(name, None)
