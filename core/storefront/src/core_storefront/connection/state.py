"""The write-ahead state record of a connection operation.

One operation runs on an overlay at a time, and keeps an owner-only JSON record
beside it: the connection's id once the start is answered, the service's origin,
the environment, the case, the registries asked for, any connection it replaces,
its phase, the request in flight, the instant the request that issued credentials
was written, and the overlay write: the digest of the bytes it writes, whether it
creates the file, and its backup. The record is written ahead: before any request
is sent its operation, request id and canonical body are written, atomically, and
the phase advances only once the reply is handled, so a resumed operation re-sends
exactly that request and never a new one. The overlay write is recorded the same
way, before the overlay is written, so a resumed operation finds a write that
landed by its digest and never writes it twice. The record holds no issued
credential.

Every write is atomic: the record is written to a private file in its own
directory, flushed, and renamed over the record, so a reader finds the old record
or the new one, never a part. The first is linked into place, so it never replaces
another operation's record.
"""

from __future__ import annotations

import os
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator

from core_storefront.connection_config import ConnectionCase

STATE_RECORD_SUFFIX = ".connection.json"
STATE_RECORD_MODE = 0o600

Phase = Literal[
    "starting",
    "started",
    "redeeming",
    "installed",
    "acknowledging",
    "acknowledged",
    "verifying",
    "verified",
    "disconnecting",
]
"""An operation's phases. ``starting`` has its start written ahead; ``started``
awaits the seller's approval; ``redeeming`` has its redeem in flight;
``installed`` has the issued credentials in the overlay and no acknowledgement
sent; ``acknowledging`` has its ``installed`` acknowledgement in flight;
``acknowledged`` and ``verifying`` await, and run, the verification; ``verified``
is done; ``disconnecting`` owes the provider the connection's disconnect."""


#: The phases a request is in flight in, written ahead as the phase opened.
_PHASES_IN_FLIGHT = frozenset({"redeeming", "acknowledging", "disconnecting"})


class StateRecordError(RuntimeError):
    """The state record cannot be read or written; names its path, never its
    content."""


class _RecordModel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class RequestInFlight(_RecordModel):
    """A request written ahead of its sending: its operation, its request id, its
    canonical body as sent, and the instant it was written."""

    operation: str = Field(min_length=1)
    request_id: str = Field(min_length=1)
    body: str
    written_at: AwareDatetime


class OverlayWritten(_RecordModel):
    """The operation's write of the overlay, recorded before it is made: the
    SHA-256 of the exact bytes it writes, whether it creates the file, and, of a
    file it does not create, its backup and the SHA-256 of the bytes it
    replaces, ``None`` for a created file."""

    written_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    created: bool
    backup: str | None = None
    original_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")


class ConnectionState(_RecordModel):
    """One operation's state record."""

    version: Literal[1] = 1
    connection: str | None = Field(default=None, min_length=1)
    service_origin: str = Field(min_length=1)
    environment: str = Field(min_length=1)
    case: ConnectionCase
    registries: tuple[str, ...]
    replaces: str | None = Field(default=None, min_length=1)
    phase: Phase
    request: RequestInFlight | None = None
    issued_at: AwareDatetime | None = None
    overlay: OverlayWritten | None = None

    @model_validator(mode="after")
    def _phase_holds_what_it_needs(self) -> ConnectionState:
        if self.phase in _PHASES_IN_FLIGHT and self.request is None:
            raise ValueError(f"the phase {self.phase} has its request in flight")
        if self.phase == "started" and self.overlay is not None and self.request is None:
            raise ValueError("an overlay write is recorded from the answer to a request in flight")
        if self.phase == "installed" and (self.issued_at is None or self.overlay is None):
            raise ValueError("the phase installed has its issue instant and overlay write")
        return self

    def _with(self, **updates: Any) -> ConnectionState:
        return type(self).model_validate({**self.model_dump(), **updates})

    def sending(
        self,
        *,
        operation: str,
        request_id: str,
        body: str,
        now: datetime,
        phase: Phase | None = None,
    ) -> ConnectionState:
        """This record with a request written ahead, in ``phase`` when the
        request opens one (``redeeming``, ``acknowledging``, ``disconnecting``)."""
        request = RequestInFlight(
            operation=operation, request_id=request_id, body=body, written_at=now
        )
        return self._with(
            request=request.model_dump(), phase=phase if phase is not None else self.phase
        )

    def advanced(self, phase: Phase, **updates: Any) -> ConnectionState:
        """This record once a reply is handled: in ``phase``, no request in flight."""
        return self._with(phase=phase, request=None, **updates)

    def installing(self, intended: OverlayWritten) -> ConnectionState:
        """This record with the overlay write about to be made, written ahead of
        it: the phase and the request in flight are kept until it has landed."""
        return self._with(overlay=intended.model_dump())

    def with_installation(self, written: OverlayWritten) -> ConnectionState:
        """This record once the credentials its request in flight was answered with
        are in the overlay: ``installed``, the window opened at the instant that
        request was written ahead, which precedes the issue on any clock."""
        if self.request is None:
            raise ValueError("credentials are installed from the answer to a request in flight")
        return self.advanced(
            "installed", issued_at=self.request.written_at, overlay=written.model_dump()
        )


def state_record_path(overlay: Path) -> Path:
    """The state record of the operation on ``overlay``."""
    return overlay.with_name(f"{overlay.name}{STATE_RECORD_SUFFIX}")


def _fsync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _staged(path: Path, state: ConnectionState) -> Path:
    payload = state.model_dump_json(indent=2).encode("utf-8") + b"\n"
    fd, raw = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    staged = Path(raw)
    try:
        os.fchmod(fd, STATE_RECORD_MODE)
        written = 0
        while written < len(payload):
            written += os.write(fd, payload[written:])
        os.fsync(fd)
    except BaseException:
        os.close(fd)
        staged.unlink(missing_ok=True)
        raise
    os.close(fd)
    return staged


def create_state_record(path: Path, state: ConnectionState) -> None:
    """Write a new operation's first record; refused while another's exists."""
    staged = _staged(path, state)
    try:
        os.link(staged, path)
    except FileExistsError:
        raise StateRecordError(
            f"another operation's state record {path} exists; resume or resolve it first"
        ) from None
    finally:
        staged.unlink(missing_ok=True)
    _fsync_directory(path.parent)


def write_state_record(path: Path, state: ConnectionState) -> None:
    """Replace the operation's record atomically."""
    staged = _staged(path, state)
    try:
        os.replace(staged, path)
    except BaseException:
        staged.unlink(missing_ok=True)
        raise
    _fsync_directory(path.parent)


def read_state_record(path: Path) -> ConnectionState | None:
    """The operation's record, ``None`` when no operation is recorded."""
    try:
        content = path.read_bytes()
    except FileNotFoundError:
        return None
    try:
        return ConnectionState.model_validate_json(content)
    except ValidationError:
        raise StateRecordError(f"the state record {path} is malformed") from None


def remove_state_record(path: Path) -> None:
    """Remove the record of an operation that has ended."""
    path.unlink(missing_ok=True)
    _fsync_directory(path.parent)


__all__ = [
    "STATE_RECORD_MODE",
    "STATE_RECORD_SUFFIX",
    "ConnectionState",
    "OverlayWritten",
    "Phase",
    "RequestInFlight",
    "StateRecordError",
    "create_state_record",
    "read_state_record",
    "remove_state_record",
    "state_record_path",
    "write_state_record",
]
