"""The guarded rollback of an operation's overlay write.

A rollback restores only an overlay that is still exactly what the operation
wrote. The state record keeps the SHA-256 of those bytes, whether the operation
created the file, and the SHA-256 of the bytes it replaced. When the overlay
matches, an existing overlay is restored from the operation's backup through the
atomic replacement in its mode with no backup, whose own checks refuse a change
made after the comparison, and the backup is then removed, ending the operation;
a created overlay is removed through the guarded removal, which deletes nothing an
edit landed in.

A rollback can be run again after it stopped, or after the seller resolved a
conflict by hand, and ends where the operation's write is already undone:

- For a created overlay, any removal stopped part way is finished first, whether
  or not a file is at the path: a file it held aside is deleted where it holds the
  written bytes, and put back where the seller had edited it, or kept where it is
  when another file has taken the path. A created overlay that does not exist is
  then removed.
- An existing overlay holding its original bytes is restored: its backup, when it
  is still there and holds those bytes too, is discarded.

A backup is used or discarded only when it holds the overlay's original bytes,
by the record's digest of them. A backup holding anything else is the seller's:
it is neither restored from nor removed, and the operation stays open until the
seller moves it out of the way.

When the overlay or its backup is anything else, nothing is rolled back, and the
conflict names the overlay, the backup, the connection's values and what resolves
it, so the seller does that by hand and runs the command again.
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from market_config import (
    StaleConfigurationError,
    atomic_write_with_backup,
    guarded_remove,
    recover_guarded_removal,
)

from core_storefront.connection.overlay import content_sha256, read_overlay


class RollbackConflict(RuntimeError):
    """The overlay is not what the operation wrote, so nothing was rolled back.

    ``kept_at`` is where the seller's file is now: the overlay's path, or, when a
    created overlay's removal found a new file at the path, its private copy beside
    it. ``backup`` is the operation's backup, kept; ``None`` for a created overlay.
    The message names what resolves the conflict: a created overlay, and any copy
    kept of it, deleted; an existing one holding its original bytes, and a backup
    that holds anything else moved out of its directory.
    """

    def __init__(
        self,
        *,
        overlay: Path,
        backup: Path | None,
        settings: Sequence[str],
        kept_at: Path | None,
        reason: str,
        created: bool,
        backup_differs: bool = False,
        holds_original: bool = False,
    ) -> None:
        self.overlay = overlay
        self.backup = backup
        self.settings = tuple(settings)
        self.kept_at = kept_at
        if backup is None:
            backup_text = "it has no backup"
        elif backup_differs:
            backup_text = (
                f"its backup {backup} is kept, and does not hold the original bytes"
            )
        elif backup.exists():
            backup_text = f"its backup {backup} is kept"
        else:
            backup_text = f"its backup {backup} is missing"
        kept_text = "" if kept_at is None or kept_at == overlay else f"; the edited file is kept at {kept_at}"
        named = ", ".join(self.settings) or "none"
        if created:
            copies = "" if kept_text == "" else " and the kept copy"
            resolution = (
                f"delete the file at that path{copies}, keeping elsewhere anything "
                "of your own in it"
            )
        else:
            steps = []
            if not holds_original:
                held = backup is not None and backup.exists() and not backup_differs
                source = ", which its backup holds" if held else ""
                steps.append(f"put back the overlay's original bytes{source}")
            if backup_differs:
                steps.append(
                    "move that backup somewhere private outside the overlay's "
                    "directory, without printing its contents"
                )
            resolution = " and ".join(steps)
        super().__init__(
            f"the secret overlay {overlay} was not rolled back: {reason}; {backup_text}"
            f"{kept_text}. The connection's values in it: {named}. To resolve it, "
            f"{resolution}, then run the command again."
        )


@dataclass(frozen=True, slots=True)
class RolledBack:
    """A rollback that completed: the overlay ``restored`` to its original bytes,
    the file the operation created ``removed``, or ``not_written``, an overlay
    still holding the original bytes its backup also holds, the backup
    discarded."""

    overlay: Path
    outcome: Literal["restored", "removed", "not_written"]


def _read_if_present(path: Path) -> bytes | None:
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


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
    original_sha256: str | None,
) -> RolledBack:
    """Undo an operation's write of ``overlay`` while it is unchanged.

    ``written_sha256``, ``created`` and ``original_sha256`` are what the state
    record keeps of the write, ``backup`` the operation's backup of an overlay it
    did not create, and ``settings`` the connection's values by their ownership
    paths, named in a conflict. Raises ``RollbackConflict`` when the overlay
    differs.
    """

    def conflict(
        reason: str,
        kept_at: Path | None = None,
        *,
        backup_differs: bool = False,
        holds_original: bool = False,
    ) -> RollbackConflict:
        return RollbackConflict(
            overlay=overlay,
            backup=backup,
            settings=settings,
            kept_at=kept_at,
            reason=reason,
            created=created,
            backup_differs=backup_differs,
            holds_original=holds_original,
        )

    if created:
        # Before the path is judged: a stopped removal may hold a copy the seller
        # edited beside it, and success would leave that copy unnoticed.
        recovered = recover_guarded_removal(overlay, written_sha256=written_sha256)
        if recovered is not None and not recovered.removed:
            raise conflict(
                "it was changed while it was being removed", kept_at=recovered.kept_at
            )
        snapshot = read_overlay(overlay)
        if snapshot.content is None:
            return RolledBack(overlay=overlay, outcome="removed")
        if content_sha256(snapshot.content) != written_sha256:
            raise conflict("it has changed since the connection's values were written")
        removal = guarded_remove(overlay, written_sha256=written_sha256)
        if not removal.removed:
            raise conflict(
                "it changed while it was being removed", kept_at=removal.kept_at
            )
        return RolledBack(overlay=overlay, outcome="removed")

    snapshot = read_overlay(overlay)
    # Judged before any conflict, so no report claims that a changed backup holds
    # the original bytes.
    original = None if backup is None else _read_if_present(backup)
    backup_differs = original is not None and content_sha256(original) != original_sha256
    if snapshot.content is None or snapshot.status is None:
        raise conflict("it no longer exists", backup_differs=backup_differs)
    digest = content_sha256(snapshot.content)
    holds_original = digest == original_sha256
    if not holds_original and digest != written_sha256:
        raise conflict(
            "it has changed since the connection's values were written",
            backup_differs=backup_differs,
        )
    if backup_differs:
        raise conflict(
            "its backup has changed since it was written",
            backup_differs=True,
            holds_original=holds_original,
        )
    if holds_original:
        if backup is None or original is None:
            return RolledBack(overlay=overlay, outcome="restored")
        backup.unlink()
        _fsync_directory(backup.parent)
        return RolledBack(overlay=overlay, outcome="not_written")
    if backup is None:
        raise conflict("the operation did not create it and names no backup to restore")
    if original is None:
        raise conflict("its backup no longer exists")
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
