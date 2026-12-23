"""The registry's key secrets, the hashes it stores in their place, and the
revocation of a key.

A key's secret is handed to its caller once and never stored or logged: the
registry keeps only its SHA-256 hash, so a leak of the database exposes hashes,
not live credentials. A revocation sets a key's revocation time once, and it
never changes. Free of the web framework, for the key routes and the issuance
service alike.

Every key line is logged on one logger, :data:`logger`, the key routes' own,
whichever module writes it.
"""

from __future__ import annotations

import hashlib
import logging
import secrets
from dataclasses import dataclass
from typing import Literal

import injected_time
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from core_registry.db.models import ApiKey

Scope = Literal["read", "write"]

logger = logging.getLogger("core_registry.api.api_key_auth")


def hash_key(raw: str) -> str:
    """The hash the registry stores for the key secret ``raw``."""

    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def key_secret() -> tuple[str, str]:
    """A fresh key secret, about 256 bits of entropy, and its hash."""

    raw = secrets.token_urlsafe(32)
    return raw, hash_key(raw)


@dataclass(frozen=True)
class Revocation:
    """What one revocation of ``key_id`` found: whether the key exists, and
    whether this revocation's write set its revocation time."""

    key_id: int
    exists: bool
    revoked: bool
    name: str | None


def set_revocation_time(db: Session, *, key_id: int) -> Revocation:
    """Set the key's revocation time only while it has none, in one conditional
    write inside the caller's transaction, which it leaves open.

    The time a caller reads back is the first one written, and never changes: a
    revocation reading the row and then writing it could overwrite a time
    another revocation set between its read and its write. A concurrent
    revocation's write finds the time set and changes nothing; on PostgreSQL it
    waits on the first's row lock, and writes the time itself only if the first
    rolls back. That holds only for a transaction on a connection no other
    session shares, such as the issuance engine's: on the application's shared
    SQLite connection a second revocation would read the first's uncommitted
    time, and its rollback undo the first's write.
    """

    written = db.execute(
        update(ApiKey)
        .where(ApiKey.id == key_id, ApiKey.revoked_at.is_(None))
        .values(revoked_at=injected_time.now_datetime())
        .execution_options(synchronize_session=False)
    )
    name = db.scalar(select(ApiKey.name).where(ApiKey.id == key_id))
    return Revocation(
        key_id=key_id, exists=name is not None, revoked=written.rowcount == 1, name=name
    )


def log_revocation(revocation: Revocation) -> None:
    """Log a committed revocation whose write set the key's revocation time:
    one line per key, however many revocations reached it."""

    if revocation.revoked:
        logger.info(
            "[API_KEY] revoked key id=%s name=%s", revocation.key_id, revocation.name
        )
