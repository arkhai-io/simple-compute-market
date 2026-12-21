"""The guarded rollback of an operation's overlay write.

A rollback restores only an overlay that is still exactly what the operation
wrote. The state record keeps the SHA-256 of those bytes and whether the operation
created the file. When the overlay matches, an existing overlay is restored from
the operation's backup through the atomic replacement in its mode with no backup,
whose own checks refuse a change made after the comparison, and the backup is then
removed, ending the operation; a created overlay is removed through the guarded
removal, which deletes nothing an edit landed in. An overlay still holding exactly
its backup's bytes was never replaced — the operation stopped after its backup and
before its write — so the backup is discarded and nothing else changes. When the
overlay differs otherwise — the seller has edited it since — nothing is rolled back: the backup is kept, and the
conflict names the overlay, the backup and the connection's values, so the seller
resolves it by hand and runs the command again.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from market_config import StaleConfigurationError, atomic_write_with_backup, guarded_remove

from core_storefront.connection.overlay import content_sha256, read_overlay


class RollbackConflict(RuntimeError):
    """The overlay is not what the operation wrote, so nothing was rolled back.

    ``kept_at`` is where the seller's file is now: the overlay's path, or, when a
    created overlay's removal found a new file at the path, its private copy beside
    it. ``backup`` is the operation's backup, kept; ``None`` for a created overlay.
    """

    def __init__(
        self,
        *,
        overlay: Path,
        backup: Path | None,
        settings: Sequence[str],
        kept_at: Path | None,
        reason: str,
    ) -> None:
        self.overlay = overlay
        self.backup = backup
        self.settings = tuple(settings)
        self.kept_at = kept_at
        if backup is None:
            backup_text = "it has no backup"
        elif backup.exists():
            backup_text = f"its backup {backup} is kept"
        else:
            backup_text = f"its backup {backup} is missing"
        kept_text = "" if kept_at is None or kept_at == overlay else f"; the edited file is kept at {kept_at}"
        named = ", ".join(self.settings) or "none"
        super().__init__(
            f"the secret overlay {overlay} was not rolled back: {reason}; {backup_text}"
            f"{kept_text}. The connection's values in it: {named}. Resolve the overlay "
            "by hand, then run the command again."
        )


@dataclass(frozen=True, slots=True)
class RolledBack:
    """A rollback that completed: the overlay ``restored`` from its backup, the
    file the operation created ``removed``, or a write that never replaced the
    overlay ``not_written``, its backup discarded."""

    overlay: Path
    outcome: Literal["restored", "removed", "not_written"]


def _holds(path: Path, content: bytes) -> bool:
    """Whether ``path`` exists holding exactly ``content``."""
    try:
        return path.read_bytes() == content
    except FileNotFoundError:
        return False


def _fsync_directory(directory: Path) -> None:
    fd = os.open(directory, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def roll_back_overlay(
    overlay: Path,
    *,
    written_sha256: str,
    created: bool,
    backup: Path | None,
    settings: Sequence[str],
) -> RolledBack:
    """Undo an operation's write of ``overlay`` while it is unchanged.

    ``written_sha256`` and ``created`` are what the state record keeps of the
    write, ``backup`` the operation's backup of an overlay it did not create, and
    ``settings`` the connection's values by their ownership paths, named in a
    conflict. Raises ``RollbackConflict`` when the overlay differs.
    """

    def conflict(reason: str, kept_at: Path | None = None) -> RollbackConflict:
        return RollbackConflict(
            overlay=overlay, backup=backup, settings=settings, kept_at=kept_at, reason=reason
        )

    snapshot = read_overlay(overlay)
    if snapshot.content is None or snapshot.status is None:
        raise conflict("it no longer exists")
    if not created and backup is not None and _holds(backup, snapshot.content):
        backup.unlink()
        _fsync_directory(backup.parent)
        return RolledBack(overlay=overlay, outcome="not_written")
    if content_sha256(snapshot.content) != written_sha256:
        raise conflict("it has changed since the connection's values were written")
    if created:
        removal = guarded_remove(overlay, written_sha256=written_sha256)
        if not removal.removed:
            raise conflict(
                "it changed while it was being removed", kept_at=removal.kept_at
            )
        return RolledBack(overlay=overlay, outcome="removed")
    if backup is None:
        raise conflict("the operation did not create it and names no backup to restore")
    try:
        original = backup.read_bytes()
    except FileNotFoundError:
        raise conflict("its backup no longer exists") from None
    try:
        atomic_write_with_backup(
            overlay,
            original=snapshot.content,
            candidate=original,
            original_stat=snapshot.status,
            backup_path=None,
        )
    except StaleConfigurationError:
        raise conflict("it changed while it was being restored") from None
    backup.unlink()
    _fsync_directory(backup.parent)
    return RolledBack(overlay=overlay, outcome="restored")


__all__ = ["RollbackConflict", "RolledBack", "roll_back_overlay"]
