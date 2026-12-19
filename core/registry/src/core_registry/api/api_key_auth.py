"""API key issuance, verification, and revocation for private registries.

Access is gated independently per direction. When
``settings.require_read_api_key`` is True, read routes (discovery,
lookups, system diagnostics) require ``Authorization: Bearer <key>``
matching a non-revoked row. When ``settings.require_write_api_key`` is
True, a write needs a grant: a key carrying ``write`` scope, or, on a
route that grants to accounts, an authenticated account, as the
registry's write rule decides
(:func:`core_registry.api.admission.admit_write`). A write key satisfies
read routes too. Operators mint and revoke keys via the ``/admin/api-keys``
routes, themselves gated by the ``REGISTRY_ADMIN_API_KEY`` env var (a
single shared secret distinct from the api_keys table).

Storage model: only ``sha256(raw_key)`` is persisted; the raw key is
returned to the operator exactly once at mint time. A DB leak
exposes hashes, not live credentials. Revocation sets ``revoked_at``
once, rather than deleting the row, preserving audit history.
"""
from __future__ import annotations

import secrets

import injected_time
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from core_registry.config import settings
from core_registry.db.database import get_db
from core_registry.db.models import ApiKey
from core_registry.key_records import (
    Scope,
    key_secret,
    log_revocation,
    logger,
    set_revocation_time,
)
from core_registry.key_records import hash_key as _hash_key


def mint_api_key(db: Session, *, name: str, scope: Scope = "read") -> tuple[str, ApiKey]:
    """Generate a fresh secret, store its hash, return both raw value
    and persisted row. The raw value is the operator's only chance to
    capture the key — emit it to the API response and never log it.

    ``scope`` defaults to ``read`` (least privilege); pass ``write`` for
    seller credentials that publish/update/delete listings.
    """
    raw, digest = key_secret()
    row = ApiKey(
        name=name,
        key_hash=digest,
        scope=scope,
        created_at=injected_time.now_datetime(),
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    logger.info("[API_KEY] minted key id=%s name=%s scope=%s", row.id, name, scope)
    return raw, row


def revoke_api_key(db: Session, *, key_id: int) -> bool:
    """Revoke the key, keeping its first revocation time, and commit. Returns
    True iff the key exists, revoked now or before. The first time holds
    against a concurrent revocation only on a session whose connection no other
    shares (:func:`core_registry.key_records.set_revocation_time`); the route's
    revocation runs on the issuance engine's for that reason."""
    revocation = set_revocation_time(db, key_id=key_id)
    db.commit()
    log_revocation(revocation)
    return revocation.exists


def seed_bootstrap_key(db: Session, raw: str) -> None:
    """Seed the key table with the operator's bootstrap key when it is empty,
    logging the seeded key's id and name, never its secret or hash.

    Lets a private registry start with a known operator secret on a fresh
    deploy without an admin POST. Idempotent: a restart with the same key is
    a no-op once the row exists.
    """
    if db.query(ApiKey).count() == 0:
        # Write scope: the bootstrap key is the operator's own
        # full-access credential (write implies read).
        seed = ApiKey(name="bootstrap", key_hash=_hash_key(raw), scope="write")
        db.add(seed)
        db.commit()
        logger.info(
            "[BOOTSTRAP] seeded api_keys with the env-provided write key id=%s name=%s",
            seed.id,
            seed.name,
        )
    else:
        logger.info("[BOOTSTRAP] api_keys table not empty; bootstrap key ignored")


def find_api_key(db: Session, raw: str) -> ApiKey | None:
    """Look up a key by its hash, revoked or not, in one query: the row, or
    ``None`` when no stored key has that hash. Constant-time hash comparison
    is provided implicitly by indexing the unique hash column.

    The write rule tells a revoked key from an unknown one with it, to name
    the revoked key in its refusal's line while answering both alike, after
    the same one query.
    """
    return db.query(ApiKey).filter(ApiKey.key_hash == _hash_key(raw)).one_or_none()


def verify_api_key(db: Session, raw: str) -> ApiKey | None:
    """Look up a key by its hash. Returns the row when active and
    not revoked, ``None`` otherwise."""
    row = find_api_key(db, raw)
    return row if row is not None and row.revoked_at is None else None


# ---------------------------------------------------------------------------
# FastAPI dependencies
# ---------------------------------------------------------------------------

def require_admin_api_key(request: Request) -> None:
    """Dependency for /admin/* routes. 401s when ``REGISTRY_ADMIN_API_KEY``
    isn't set on the server, OR when the request's
    ``Authorization: Bearer <key>`` doesn't match it.

    The admin key is a single shared secret deliberately — operators
    are expected to store it out-of-band (env var, secret manager).
    No DB row, no minting flow.
    """
    if not settings.admin_api_key:
        raise HTTPException(
            status_code=401,
            detail="Admin endpoints disabled — REGISTRY_ADMIN_API_KEY not set",
        )
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Admin bearer token required")
    candidate = auth.removeprefix("Bearer ").strip()
    if not secrets.compare_digest(candidate, settings.admin_api_key):
        raise HTTPException(status_code=401, detail="Invalid admin token")


def _verify_bearer(request: Request, db: Session) -> ApiKey:
    """Pull ``Authorization: Bearer <key>`` and resolve it to an active
    row, or 401."""
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="API key required")
    raw = auth.removeprefix("Bearer ").strip()
    row = verify_api_key(db, raw) if raw else None
    if row is None:
        raise HTTPException(status_code=401, detail="Invalid or revoked API key")
    return row


def require_read_access(
    request: Request, db: Session = Depends(get_db),
) -> None:
    """Dependency for read routes. No-op when
    ``settings.require_read_api_key`` is False (public discovery);
    otherwise any active key (read or write scope) is accepted."""
    if not settings.require_read_api_key:
        return
    _verify_bearer(request, db)

