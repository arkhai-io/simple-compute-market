"""Structured stage-boundary logging for storefront runtimes."""

from __future__ import annotations

import asyncio
import json
import logging
import sqlite3
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import injected_time
from market_core.schemas import json_safe_wire_value
from market_identity import Identity, Signer


_logger = logging.getLogger("stage")
_db_path: str | None = None
RUN_LOG_VERSION = 2
_FORBIDDEN_KEYS = frozenset(
    {
        "credential",
        "credentials",
        "identity_credential",
        "mnemonic",
        "private_key",
        "secret",
        "secret_key",
        "seed",
        "seed_phrase",
        "signing_key",
    }
)


def _public_value(value: Any) -> Any:
    if isinstance(value, Identity):
        return value.model_dump(mode="json")
    if isinstance(value, Signer):
        raise ValueError("signers cannot be written to storefront run logs")
    if isinstance(value, (bytes, bytearray, memoryview)):
        raise ValueError("binary signing material cannot be written to storefront run logs")
    if isinstance(value, dict):
        forbidden = sorted(
            str(key)
            for key in value
            if (
                (normalized := str(key).lower().replace("-", "_"))
                in _FORBIDDEN_KEYS
                or normalized.replace("_", "").endswith("privatekey")
            )
        )
        if forbidden:
            raise ValueError(
                f"private signing material cannot be logged: {forbidden!r}"
            )
        return {key: _public_value(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_public_value(item) for item in value]
    if isinstance(value, int) and not isinstance(value, bool):
        # Same rule the wire contract uses everywhere else: an integer with
        # no canonical JSON number form travels as a decimal string. The
        # events route serves these payloads in a signed response.
        return json_safe_wire_value(value)
    return value




def set_stage_event_db_path(db_path: str | None) -> None:
    """Set the SQLite DB path used for best-effort stage-event persistence."""
    global _db_path
    _db_path = db_path or None


#: Each reader waiting for an event: the loop it waits on, and what wakes it there.
_waiting: set[tuple[asyncio.AbstractEventLoop, asyncio.Event]] = set()
_waiting_lock = threading.Lock()


@contextmanager
def stage_event_arrivals() -> Iterator[asyncio.Event]:
    """An event set each time this process writes a stage event, while the block runs.

    A reader clears it, reads the log, and waits on it only when the read found
    nothing: a write after the read then sets it, so none is missed between the two.
    It says an event was written, not which, and nothing of another process's writes.
    """
    waiter = (asyncio.get_running_loop(), asyncio.Event())
    with _waiting_lock:
        _waiting.add(waiter)
    try:
        yield waiter[1]
    finally:
        with _waiting_lock:
            _waiting.discard(waiter)


def _announce() -> None:
    """Wake every waiting reader, from whichever thread wrote the event."""
    with _waiting_lock:
        waiting = list(_waiting)
    for loop, arrived in waiting:
        try:
            loop.call_soon_threadsafe(arrived.set)
        except RuntimeError:
            # The loop closed with its reader still registered: nothing waits there.
            continue


def _persist(entry: dict[str, Any]) -> None:
    """Best-effort write to the stage_events SQLite table."""
    if not _db_path:
        return
    try:
        conn = sqlite3.connect(_db_path, timeout=2)
        try:
            conn.execute(
                """INSERT INTO stage_events (ts, stage, event, negotiation_id, listing_id, escrow_uid, data)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    entry["ts"],
                    entry["stage"],
                    entry["event"],
                    entry.get("negotiation_id"),
                    entry.get("listing_id") or entry.get("our_listing_id") or entry.get("negotiation_id"),
                    entry.get("escrow_uid"),
                    json.dumps(entry, default=str),
                ),
            )
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass


def stage_event(stage: str, event: str, **fields: Any) -> None:
    """Emit a structured stage-boundary log entry."""
    public_fields = _public_value(fields)
    entry = {
        "version": RUN_LOG_VERSION,
        "ts": injected_time.now_datetime().isoformat(),
        "stage": stage,
        "event": event,
        **public_fields,
    }
    _logger.info(json.dumps(entry, default=str))
    _persist(entry)
    _announce()
