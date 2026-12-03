"""The inference service composed with signed authentication; its modules resolve configuration at import."""

from __future__ import annotations

import importlib
import json
import sys
import uuid
from base64 import urlsafe_b64encode
from pathlib import Path
from typing import Any

import injected_time
from arkhai_api_authority import create_db_engine, migrate_database
from market_identity import (
    Ed25519Signer,
    MarketRequest,
    TrustedIdentitySet,
    canonical_json,
    sign_market_request,
)

# Deterministic development seeds for these tests only; never used on any network.
AUTHORITY_SEED = b"inference-authority-seed-32byte!"
AUTHORITY = Ed25519Signer(AUTHORITY_SEED)
STOREFRONT_SIGNER = Ed25519Signer(b"inference-storefront-seed-32-by!")
GATEWAY_SIGNER = Ed25519Signer(b"inference-gateway-seed-32-bytes!")
IMPOSTOR_SIGNER = Ed25519Signer(b"inference-impostor-seed-32-byte!")
OPERATOR_SIGNER = Ed25519Signer(b"inference-operator-seed-32-byte!")
AUTHORITIES = TrustedIdentitySet(identities=(AUTHORITY.identity,))

_MODULES = (
    "inference_service.main",
    "inference_service.admission",
    "inference_service.identity",
    "inference_service.config",
    "inference_service.container",
)


def load_signed_app(directory: Path, monkeypatch) -> Any:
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
    unload_service_modules()
    main = importlib.import_module("inference_service.main")
    migrate_service_database(directory / "inference.db")
    importlib.import_module("inference_service.container").init()
    return main.app


def migrate_service_database(path: Path) -> None:
    """Build the database as the service's migration command does; startup refuses any other."""
    chain = importlib.import_module("inference_service.migrate").CHAIN
    engine = create_db_engine(f"sqlite:///{path}", is_sqlite=True)
    try:
        migrate_database(engine, chain)
    finally:
        engine.dispose()


def unload_service_modules() -> None:
    for name in _MODULES:
        sys.modules.pop(name, None)


def signed_request(
    *,
    signer: Ed25519Signer,
    role: str,
    method: str,
    operation: str,
    resource: str | None,
    body: Any = None,
    request_id: str | None = None,
    at: int | None = None,
) -> tuple[dict[str, str], bytes]:
    """The headers and exact bytes of a request no typed client sends, signed by
    the profile at ``at``, the process's instant unless given."""
    content = b"" if body is None else canonical_json(body)
    now = injected_time.now() if at is None else at
    request = MarketRequest(
        method=method.upper(),
        role=role,
        operation=operation,
        resource=resource,
        request_id=request_id or uuid.uuid4().hex,
        origin=now,
    )
    signed = sign_market_request(signer=signer, request=request, body=content, created=now, audience=AUTHORITIES)
    headers = dict(signed.headers)
    if body is not None:
        headers["Content-Type"] = "application/json"
    return headers, content
