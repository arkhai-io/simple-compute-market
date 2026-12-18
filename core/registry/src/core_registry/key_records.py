"""The registry's key secrets, and the hashes it stores in their place.

A key's secret is handed to its caller once and never stored or logged: the
registry keeps only its SHA-256 hash, so a leak of the database exposes hashes,
not live credentials. Free of the web framework, for the key routes and the
issuance service alike.

Every key line is logged on one logger, :data:`logger`, the key routes' own,
whichever module writes it.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from typing import Literal

Scope = Literal["read", "write"]

logger = logging.getLogger("core_registry.api.api_key_auth")


def hash_key(raw: str) -> str:
    """The hash the registry stores for the key secret ``raw``."""

    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def key_secret() -> tuple[str, str]:
    """A fresh key secret, about 256 bits of entropy, and its hash."""

    raw = secrets.token_urlsafe(32)
    return raw, hash_key(raw)
