"""Key issuance by issuance id, and the exact-key revoke, each serialized by
the database's own lock.

A caller names an issuance with an issuance id. The first request under an id
mints one key and records the id beside it in one transaction; every later
request under the id is answered from that record: the key's receipt when its
input equals the key row's own name and scope, a conflict when it differs, and a
refusal for an id withdrawn before it minted. A withdrawal closes an id without
minting: it reports the key the id minted, or records the id withdrawn with no
key, so that nothing mints under it later. An id stays bound to what it
recorded, and only the minting answer carries a secret. A revocation retires
exactly one key, setting its revocation time once
(:func:`core_registry.key_records.set_revocation_time`).

Every issuance or withdrawal states the registry authority it is meant for, and
a revocation may; one meant for another registry is refused before any database
work: issuance ids and key ids mean nothing outside the registry that recorded
them.

Each operation runs in one transaction of a session of the issuance engine
(:func:`core_registry.db.database.issuance_engine`), which holds the lock that
serializes it. On SQLite that is the database's write lock, taken before the
record is read, so a second writer of the id waits and then reads the committed
record. On PostgreSQL it is the issuance row's key: a second writer that read no
record waits on the first's uncommitted insert, and, once that commits, finds the
key taken, rolls back its own transaction alone, and answers from the record the
first committed. A revocation holds the lock its write needs: SQLite's database write lock, taken
by ``BEGIN IMMEDIATE``, or PostgreSQL's lock on the key row its conditional
update writes, so a concurrent one waits and then finds the time set. A wait beyond the engine's bound rolls back
only the waiting transaction and is refused busy, an outcome its caller resolves
by repeating the same request.

Every line is logged on the key lines' logger, naming the issuance id or the
key's id, never a secret or hash.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import TypeVar

import injected_time
from psycopg2 import errors as postgres_errors
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError, OperationalError, TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

from core_registry.db.models import ApiKey, ApiKeyIssuance
from core_registry.key_records import (
    Revocation,
    Scope,
    key_secret,
    log_revocation,
    logger,
    set_revocation_time,
)

_Outcome = TypeVar("_Outcome")

#: Seconds a busy refusal asks its caller to wait before repeating the request.
RETRY_AFTER_SECONDS = 1


@dataclass(frozen=True)
class IssuedKey:
    """A key's metadata as an issuance reports it, its times aware in UTC: never
    its secret or hash."""

    id: int
    name: str
    scope: str
    created_at: datetime
    revoked_at: datetime | None


@dataclass(frozen=True)
class Minted:
    """The issuance minted its key now; ``secret`` is the only copy of it."""

    registry_authority: str
    issuance_id: str
    key: IssuedKey
    secret: str


@dataclass(frozen=True)
class Repeated:
    """An earlier request under the issuance id minted ``key`` with this input."""

    registry_authority: str
    issuance_id: str
    key: IssuedKey


@dataclass(frozen=True)
class Withdrawal:
    """The issuance id is withdrawn: at ``withdrawn_at``, the first withdrawal's
    time, aware in UTC, with the key it minted, or with none."""

    registry_authority: str
    issuance_id: str
    withdrawn_at: datetime
    key: IssuedKey | None


@dataclass(eq=False)
class KeyIssuanceRefused(Exception):
    """A refusal, its HTTP status and its body: ``code``, ``detail`` and the
    fields naming what it refuses. Nothing was written."""

    status: int
    code: str
    detail: str
    fields: dict[str, object] = field(default_factory=dict)
    retry_after: int | None = None

    def body(self) -> dict[str, object]:
        return {"code": self.code, "detail": self.detail, **self.fields}


class LockWaitExpired(Exception):
    """The operation waited beyond its bound for another's lock, or for a
    connection of the issuance pool; its own transaction rolled back or never
    began, so it wrote nothing."""


def lock_wait_expired(error: OperationalError) -> bool:
    """Whether ``error`` is a lock wait that exceeded the issuance engine's
    bound: SQLite's busy timeout, or PostgreSQL's ``lock_timeout``."""

    cause = error.orig
    if isinstance(cause, sqlite3.OperationalError):
        return cause.sqlite_errorcode & 0xFF == sqlite3.SQLITE_BUSY
    return isinstance(cause, postgres_errors.LockNotAvailable)


def _utc(instant: datetime) -> datetime:
    """``instant`` as an aware UTC time: the store reads its times back naive in
    UTC, and a row written in this transaction still holds the aware time it was
    given."""

    return (
        instant.replace(tzinfo=timezone.utc)
        if instant.tzinfo is None
        else instant.astimezone(timezone.utc)
    )


def _issued(key: ApiKey) -> IssuedKey:
    return IssuedKey(
        id=key.id,
        name=key.name,
        scope=key.scope,
        created_at=_utc(key.created_at),
        revoked_at=None if key.revoked_at is None else _utc(key.revoked_at),
    )


def _issuance_refused(code: str, detail: str, issuance_id: str) -> KeyIssuanceRefused:
    return KeyIssuanceRefused(
        status=409, code=code, detail=detail, fields={"issuance_id": issuance_id}
    )


def _issuance_busy(issuance_id: str) -> KeyIssuanceRefused:
    return KeyIssuanceRefused(
        status=503,
        code="issuance_busy",
        detail=(
            "the request waited too long for the database; the outcome is uncertain: "
            "repeat the same request under the same issuance id"
        ),
        fields={"issuance_id": issuance_id},
        retry_after=RETRY_AFTER_SECONDS,
    )


def _revocation_busy(key_id: int) -> KeyIssuanceRefused:
    return KeyIssuanceRefused(
        status=503,
        code="revocation_busy",
        detail=(
            "the revocation waited too long for the database; the outcome is uncertain: "
            "repeat the same revocation"
        ),
        fields={"key_id": key_id},
        retry_after=RETRY_AFTER_SECONDS,
    )


class KeyIssuance:
    """Issuance and withdrawal by issuance id, and the exact-key revoke, for the
    registry whose authority principal is ``registry_authority``, over one
    session of the issuance engine, each in a transaction of its own.

    Every write is one of four narrow persistence steps, :meth:`_mint`,
    :meth:`_record_withdrawal`, :meth:`_mark_withdrawn` and :meth:`_revoke`,
    each run inside the transaction holding the lock and returning before it
    commits.
    """

    def __init__(self, session: Session, *, registry_authority: str) -> None:
        self._session = session
        self._authority = registry_authority

    def issue(
        self, issuance_id: str, *, name: str, scope: Scope, expected_authority: str
    ) -> Minted | Repeated:
        """Mint the issuance's key, or answer the key an earlier request under
        ``issuance_id`` minted with the same ``name`` and ``scope``.

        Raises :class:`KeyIssuanceRefused`, having written nothing, for a request
        meant for another registry (412), an id that minted a key with other
        input or was withdrawn with no key (409), or a wait beyond the bound
        (503).
        """

        self.require_authority(expected_authority)
        try:
            outcome = self._serialized(
                lambda: self._issue(issuance_id, name=name, scope=scope)
            )
        except KeyIssuanceRefused as refused:
            reason = refused.code.removeprefix("issuance_")
            logger.info(
                "[API_KEY] issuance refused issuance=%s reason=%s", issuance_id, reason
            )
            raise
        except LockWaitExpired:
            logger.info(
                "[API_KEY] issuance refused issuance=%s reason=busy", issuance_id
            )
            raise _issuance_busy(issuance_id) from None
        if isinstance(outcome, Minted):
            logger.info(
                "[API_KEY] minted key id=%s name=%s scope=%s issuance=%s",
                outcome.key.id,
                outcome.key.name,
                outcome.key.scope,
                issuance_id,
            )
        else:
            logger.info(
                "[API_KEY] issuance repeated issuance=%s key id=%s",
                issuance_id,
                outcome.key.id,
            )
        return outcome

    def withdraw(self, issuance_id: str, *, expected_authority: str) -> Withdrawal:
        """Close ``issuance_id`` without minting or revoking: record its
        withdrawal once, and report the key it minted, or none.

        Raises :class:`KeyIssuanceRefused`, having written nothing, for a request
        meant for another registry (412) or a wait beyond the bound (503).
        """

        self.require_authority(expected_authority)
        try:
            outcome = self._serialized(lambda: self._withdraw(issuance_id))
        except LockWaitExpired:
            logger.info(
                "[API_KEY] issuance refused issuance=%s reason=busy", issuance_id
            )
            raise _issuance_busy(issuance_id) from None
        logger.info(
            "[API_KEY] issuance withdrawn issuance=%s key %s",
            issuance_id,
            "none" if outcome.key is None else f"id={outcome.key.id}",
        )
        return outcome

    def revoke(self, key_id: int, *, expected_authority: str | None = None) -> bool:
        """Revoke exactly the key ``key_id``, keeping its first revocation time;
        return whether the key exists, revoked now or before. Only the
        revocation whose write set the time logs it.

        Raises :class:`KeyIssuanceRefused`, having revoked nothing, for a
        revocation stating another registry's authority (412) or a wait beyond
        the bound (503).
        """

        if expected_authority is not None:
            self.require_authority(expected_authority)
        try:
            revocation = self._serialized(lambda: self._revoke(key_id))
        except LockWaitExpired:
            raise _revocation_busy(key_id) from None
        log_revocation(revocation)
        return revocation.exists

    def require_authority(self, expected_authority: str) -> None:
        """Refuse a request meant for another registry, before any database
        work: only the registry's own principal, exactly, proceeds."""

        if expected_authority != self._authority:
            raise KeyIssuanceRefused(
                status=412,
                code="authority_mismatch",
                detail=(
                    "the request is meant for another registry; this registry's authority is "
                    f"{self._authority}"
                ),
                fields={"registry_authority": self._authority},
            )

    def _serialized(self, work: Callable[[], _Outcome]) -> _Outcome:
        """Run ``work`` in a transaction of its own, committed once it returns.

        On PostgreSQL a writer that found no record and lost the race to insert
        it is refused the issuance id's key once the winner commits; its
        transaction rolls back alone, and ``work`` runs once more, reading the
        record the winner committed. SQLite's write lock, taken before the read,
        leaves no such race.
        """

        for attempt in (1, 2):
            try:
                with self._session.begin():
                    return work()
            except IntegrityError:
                if attempt == 2:
                    raise
            except OperationalError as error:
                if lock_wait_expired(error):
                    raise LockWaitExpired() from error
                raise
            except PoolTimeout as error:
                raise LockWaitExpired() from error
        raise AssertionError("unreachable")

    def _find(self, issuance_id: str) -> tuple[ApiKeyIssuance, ApiKey | None] | None:
        found = self._session.execute(
            select(ApiKeyIssuance, ApiKey)
            .outerjoin(ApiKey, ApiKey.id == ApiKeyIssuance.key_id)
            .where(ApiKeyIssuance.issuance_id == issuance_id)
        ).one_or_none()
        return None if found is None else (found[0], found[1])

    def _issue(self, issuance_id: str, *, name: str, scope: Scope) -> Minted | Repeated:
        found = self._find(issuance_id)
        if found is None:
            secret, key = self._mint(issuance_id, name=name, scope=scope)
            return Minted(self._authority, issuance_id, _issued(key), secret)
        record, key = found
        if record.key_id is None or key is None:
            raise _issuance_refused(
                "issuance_withdrawn",
                "the issuance id was withdrawn with no key and mints none",
                issuance_id,
            )
        # The repeat is compared with the key row itself, which no route renames
        # or rescopes, so the record holds no copy of the request to drift from.
        if key.name != name or key.scope != scope:
            raise _issuance_refused(
                "issuance_conflict",
                "the issuance id minted a key with another name or scope",
                issuance_id,
            )
        return Repeated(self._authority, issuance_id, _issued(key))

    def _mint(self, issuance_id: str, *, name: str, scope: Scope) -> tuple[str, ApiKey]:
        """Insert the issuance's record, then its key, binding the one to the
        other, in the transaction holding the lock; return the key's secret and
        its row.

        The record goes first, so on PostgreSQL a second writer of the id waits
        on its key before inserting a key of its own.
        """

        now = injected_time.now_datetime()
        record = ApiKeyIssuance(issuance_id=issuance_id, created_at=now)
        self._session.add(record)
        self._session.flush()
        secret, digest = key_secret()
        key = ApiKey(name=name, key_hash=digest, scope=scope, created_at=now)
        self._session.add(key)
        self._session.flush()
        record.key_id = key.id
        self._session.flush()
        return secret, key

    def _withdraw(self, issuance_id: str) -> Withdrawal:
        found = self._find(issuance_id)
        if found is None:
            withdrawn_at = injected_time.now_datetime()
            self._record_withdrawal(issuance_id, withdrawn_at)
            return Withdrawal(self._authority, issuance_id, _utc(withdrawn_at), None)
        record, key = found
        if record.withdrawn_at is None:
            self._mark_withdrawn(issuance_id, injected_time.now_datetime())
        withdrawn_at = self._session.scalar(
            select(ApiKeyIssuance.withdrawn_at).where(
                ApiKeyIssuance.issuance_id == issuance_id
            )
        )
        return Withdrawal(
            self._authority,
            issuance_id,
            _utc(withdrawn_at),
            None if key is None else _issued(key),
        )

    def _mark_withdrawn(self, issuance_id: str, withdrawn_at: datetime) -> None:
        """Set the withdrawal time of an issuance that minted a key, unless it
        has one, in the transaction holding the lock.

        Conditional, so a concurrent withdrawal that committed first keeps its
        time: on PostgreSQL this update waits on that one's row lock, then finds
        the time set and changes nothing.
        """

        self._session.execute(
            update(ApiKeyIssuance)
            .where(
                ApiKeyIssuance.issuance_id == issuance_id,
                ApiKeyIssuance.withdrawn_at.is_(None),
            )
            .values(withdrawn_at=withdrawn_at)
            .execution_options(synchronize_session=False)
        )

    def _revoke(self, key_id: int) -> Revocation:
        """Set the key's revocation time unless it has one, in the transaction
        holding the lock."""

        return set_revocation_time(self._session, key_id=key_id)

    def _record_withdrawal(self, issuance_id: str, withdrawn_at: datetime) -> None:
        """Insert the record of an id withdrawn with no key, in the transaction
        holding the lock, so no later issuance under the id mints."""

        self._session.add(
            ApiKeyIssuance(
                issuance_id=issuance_id,
                created_at=withdrawn_at,
                withdrawn_at=withdrawn_at,
            )
        )
        self._session.flush()
