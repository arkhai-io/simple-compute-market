"""A connection's values merged into the storefront's own secret overlay.

The overlay is the operator's ``storefront.secrets.toml``. Only the connection's
values are written — each registry's ``[registry.auth]`` entry, the Payments key,
the Mediation key's ``api_key`` and the installed marker — and every other value
and comment is kept as it was, which ``tomlkit`` preserves. A missing overlay is
created exclusively at 0600 with no backup. An existing one is replaced through
``market_config``'s atomic replacement, which refuses an original changed since it
was read and first writes the operation's exact backup,
``<overlay>.<connection>.bak``, at 0600. A backup is removed only when its
operation ends, so one still beside the overlay is an operation not yet ended,
and a new one is refused while it is there: two operations never overlap. The
operation's own backup, which its state record names, never refuses its own
resumption: an own backup that is still an exact copy of the overlay is a write
that never landed, and is discarded before the write is made again.
"""

from __future__ import annotations

import hashlib
import os
import stat
import tempfile
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import tomlkit
from market_config import atomic_write_with_backup

from core_storefront.connection.settings import ConnectionValues, install_marker
from core_storefront.connection.state import OverlayWritten

OVERLAY_MODE = 0o600
"""The mode a created overlay is written at."""


class OverlayError(RuntimeError):
    """The overlay cannot be read or written as the installation needs. The
    message names paths and settings, never a value."""


@dataclass(frozen=True, slots=True)
class OverlaySnapshot:
    """The overlay as read: its bytes and status, or ``None`` for both when it
    does not exist. Its bytes hold secrets, so they are never in the ``repr``."""

    path: Path
    content: bytes | None = field(repr=False)
    status: os.stat_result | None = field(repr=False)

    @property
    def exists(self) -> bool:
        return self.content is not None


@dataclass(frozen=True, slots=True)
class OverlayWrite:
    """What an installation wrote: the digest of the overlay's new bytes, whether
    it created the file, and, ``None`` for a created file, the operation's backup
    and the digest of the bytes replaced."""

    written_sha256: str
    created: bool
    backup: Path | None
    original_sha256: str | None

    def recorded(self) -> OverlayWritten:
        """The write as the state record keeps it."""
        return OverlayWritten(
            written_sha256=self.written_sha256,
            created=self.created,
            backup=None if self.backup is None else str(self.backup),
            original_sha256=self.original_sha256,
        )


def backup_path(overlay: Path, connection: str) -> Path:
    """The backup an operation on ``connection`` keeps of the overlay."""
    return overlay.with_name(f"{overlay.name}.{connection}.bak")


def operation_backups(overlay: Path) -> tuple[Path, ...]:
    """Each operation's backup beside the overlay, sorted by name."""
    prefix, suffix = f"{overlay.name}.", ".bak"
    return tuple(
        sorted(
            entry
            for entry in overlay.parent.iterdir()
            if entry.name.startswith(prefix)
            and entry.name.endswith(suffix)
            and len(entry.name) > len(prefix) + len(suffix)
        )
    )


def open_operation_backups(overlay: Path, *, own_backup: Path | None = None) -> tuple[Path, ...]:
    """Each backup of another operation beside the overlay: every operation's
    backup but ``own_backup``, the one the resumed operation's record names."""
    return tuple(path for path in operation_backups(overlay) if path != own_backup)


def refuse_open_operations(overlay: Path, *, own_backup: Path | None = None) -> None:
    """Refuse an operation while another operation's backup remains, naming it."""
    pending = open_operation_backups(overlay, own_backup=own_backup)
    if pending:
        names = ", ".join(str(path) for path in pending)
        raise OverlayError(
            f"another operation on {overlay} has not ended: its backup {names} remains; "
            "resume or resolve that operation first"
        )


def read_overlay(path: Path) -> OverlaySnapshot:
    """The overlay's bytes and status as they are now; a missing one is empty."""
    try:
        status = path.lstat()
    except FileNotFoundError:
        return OverlaySnapshot(path=path, content=None, status=None)
    if not stat.S_ISREG(status.st_mode):
        raise OverlayError(f"the secret overlay {path} is not a regular file")
    return OverlaySnapshot(path=path, content=path.read_bytes(), status=status)


def parse_overlay(content: bytes | None, path: Path) -> dict[str, Any]:
    """The overlay's settings as plain TOML, ``{}`` for none."""
    if content is None:
        return {}
    try:
        return tomllib.loads(content.decode("utf-8"))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError):
        # The parser's message quotes the text it stopped at, which may be a
        # secret, so it is not carried.
        raise OverlayError(f"the secret overlay {path} is not valid UTF-8 TOML") from None


def merge_connection_values(content: bytes | None, values: ConnectionValues, path: Path) -> bytes:
    """The overlay's bytes with the connection's values written into them."""
    if content is None:
        document = tomlkit.document()
    else:
        try:
            document = tomlkit.parse(content.decode("utf-8"))
        except (UnicodeDecodeError, tomlkit.exceptions.ParseError):
            raise OverlayError(f"the secret overlay {path} is not valid UTF-8 TOML") from None
    for setting, value in values.entries():
        setting.install(document, value)
    install_marker(document, values)
    return tomlkit.dumps(document).encode("utf-8")


def _fsync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _create_overlay(path: Path, content: bytes) -> None:
    """Create the overlay whole: its bytes staged in a private file beside it, at
    0600, then linked into place, which refuses a path already taken, so the path
    never holds a partial overlay, whenever the process stops."""
    fd, raw = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    staged = Path(raw)
    try:
        try:
            os.fchmod(fd, OVERLAY_MODE)
            written = 0
            while written < len(content):
                written += os.write(fd, content[written:])
            os.fsync(fd)
        finally:
            os.close(fd)
        try:
            os.link(staged, path)
        except FileExistsError:
            raise OverlayError(
                f"the secret overlay {path} appeared while it was being created; retry"
            ) from None
    finally:
        staged.unlink(missing_ok=True)
    _fsync_directory(path.parent)


def intended_write(snapshot: OverlaySnapshot, candidate: bytes, connection: str) -> OverlayWrite:
    """The write ``candidate`` makes over ``snapshot``, before it is made, so the
    state record can keep it ahead of the write."""
    original = snapshot.content
    return OverlayWrite(
        written_sha256=content_sha256(candidate),
        created=original is None,
        backup=None if original is None else backup_path(snapshot.path, connection),
        original_sha256=None if original is None else content_sha256(original),
    )


def _discard_unlanded_backup(snapshot: OverlaySnapshot, backup: Path) -> None:
    """Remove the operation's own backup where it is an exact copy of the overlay,
    which is a write begun and never landed; refuse one that is anything else."""
    try:
        held = backup.read_bytes()
    except FileNotFoundError:
        return
    if held != snapshot.content:
        raise OverlayError(
            f"the operation's backup {backup} differs from the secret overlay "
            f"{snapshot.path}; resolve the overlay from it by hand first"
        )
    backup.unlink()
    _fsync_directory(backup.parent)


def write_overlay(snapshot: OverlaySnapshot, candidate: bytes, connection: str) -> OverlayWrite:
    """Write ``candidate`` over the overlay ``snapshot`` read.

    A missing overlay is created exclusively, with no backup. An existing one is
    replaced only while it is still the snapshot, its exact bytes first kept as
    the operation's backup; a change made meanwhile raises
    ``StaleConfigurationError`` with nothing written. Another operation's backup
    refuses the write.
    """
    path = snapshot.path
    intended = intended_write(snapshot, candidate, connection)
    own_backup = backup_path(path, connection)
    refuse_open_operations(path, own_backup=own_backup)
    if snapshot.content is None or snapshot.status is None:
        _create_overlay(path, candidate)
        return intended
    _discard_unlanded_backup(snapshot, own_backup)
    atomic_write_with_backup(
        path,
        original=snapshot.content,
        candidate=candidate,
        original_stat=snapshot.status,
        backup_path=own_backup,
    )
    return intended


def overlay_sha256(path: Path) -> str | None:
    """The SHA-256 of the overlay's bytes now, ``None`` when it does not exist:
    what a resumed operation compares with the write its record keeps."""
    content = read_overlay(path).content
    return None if content is None else content_sha256(content)


def content_sha256(content: bytes) -> str:
    """The SHA-256 of a file's exact bytes, as the state record keeps the
    overlay's."""
    return hashlib.sha256(content).hexdigest()


__all__ = [
    "OVERLAY_MODE",
    "OverlayError",
    "OverlaySnapshot",
    "OverlayWrite",
    "backup_path",
    "content_sha256",
    "merge_connection_values",
    "intended_write",
    "open_operation_backups",
    "operation_backups",
    "overlay_sha256",
    "parse_overlay",
    "read_overlay",
    "refuse_open_operations",
    "write_overlay",
]
